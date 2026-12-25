use std::collections::HashMap;
use std::collections::hash_map::Entry;
use std::net::SocketAddr;
use std::panic::AssertUnwindSafe;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use axum::body::{Body, Bytes};
use axum::extract::ws::{CloseFrame, Message, WebSocket, WebSocketUpgrade};
use axum::extract::{ConnectInfo, Path, Request as AxumRequest, State};
use axum::http::{HeaderMap, HeaderName, HeaderValue, StatusCode};
use axum::response::Response as AxumResponse;
use axum::routing::{MethodFilter, MethodRouter};
use axum::Router;
use futures_util::{SinkExt, StreamExt};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyList, PyModule};
use tokio::runtime::Runtime;
use tokio::sync::{mpsc, oneshot};

const MAX_BODY_BYTES: usize = 100 * 1024 * 1024;
const INTERNAL_ERROR_BODY: &[u8] = b"{\"detail\":\"Internal Server Error\"}";

// ---------------------------------------------------------------------------
// Request object handed to the Python dispatcher
// ---------------------------------------------------------------------------

#[pyclass(module = "fastapi_rs._core", frozen)]
struct NativeRequest {
    route_id: u32,
    method: String,
    path: String,
    query_string: String,
    query_pairs: Vec<(String, String)>,
    headers: Vec<(String, String)>,
    path_params: HashMap<String, String>,
    body: Bytes,
    client_host: Option<String>,
    client_port: Option<u16>,
}

#[pymethods]
impl NativeRequest {
    #[getter]
    fn route_id(&self) -> u32 {
        self.route_id
    }

    #[getter]
    fn method(&self) -> &str {
        &self.method
    }

    #[getter]
    fn path(&self) -> &str {
        &self.path
    }

    #[getter]
    fn query_string(&self) -> &str {
        &self.query_string
    }

    #[getter]
    fn client_host(&self) -> Option<&str> {
        self.client_host.as_deref()
    }

    #[getter]
    fn client_port(&self) -> Option<u16> {
        self.client_port
    }

    #[getter]
    fn body<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.body)
    }

    fn path_params_dict<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let d = PyDict::new(py);
        for (k, v) in &self.path_params {
            d.set_item(k, v)?;
        }
        Ok(d)
    }

    fn query_items<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyList>> {
        PyList::new(
            py,
            self.query_pairs
                .iter()
                .map(|(k, v)| (k.as_str(), v.as_str())),
        )
    }

    fn header_items<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyList>> {
        PyList::new(
            py,
            self.headers.iter().map(|(k, v)| (k.as_str(), v.as_str())),
        )
    }
}

// ---------------------------------------------------------------------------
// Response crossing back from Python to Rust
// ---------------------------------------------------------------------------

enum RawBody {
    Full(Vec<u8>),
    Stream(mpsc::UnboundedReceiver<Bytes>),
}

struct RawResponse {
    status: u16,
    headers: Vec<(Vec<u8>, Vec<u8>)>,
    body: RawBody,
}

impl RawResponse {
    fn internal_error() -> Self {
        RawResponse {
            status: 500,
            headers: vec![(b"content-type".to_vec(), b"application/json".to_vec())],
            body: RawBody::Full(INTERNAL_ERROR_BODY.to_vec()),
        }
    }
}

// ---------------------------------------------------------------------------
// Streaming response bridge: Python generator -> tokio channel -> axum Body
// ---------------------------------------------------------------------------

#[pyclass(module = "fastapi_rs._core")]
struct StreamWriter {
    tx: Mutex<Option<mpsc::UnboundedSender<Bytes>>>,
}

#[pymethods]
impl StreamWriter {
    /// Send one chunk. Raises RuntimeError once the client has disconnected.
    fn send(&self, data: &Bound<'_, PyAny>) -> PyResult<()> {
        let bytes = bytes_like(data).map_err(PyValueError::new_err)?;
        let mut guard = self
            .tx
            .lock()
            .map_err(|_| PyRuntimeError::new_err("stream lock poisoned"))?;
        let Some(tx) = guard.as_ref() else {
            return Err(PyRuntimeError::new_err("stream closed"));
        };
        if tx.send(Bytes::from(bytes)).is_err() {
            guard.take();
            return Err(PyRuntimeError::new_err("stream closed"));
        }
        Ok(())
    }

    /// End the HTTP response body after the chunks sent so far.
    fn close(&self) {
        if let Ok(mut guard) = self.tx.lock() {
            guard.take();
        }
    }

    #[getter]
    fn closed(&self) -> bool {
        self.tx
            .lock()
            .map(|guard| match guard.as_ref() {
                Some(tx) => tx.is_closed(),
                None => true,
            })
            .unwrap_or(true)
    }
}

#[pyclass(module = "fastapi_rs._core")]
struct StreamHandle {
    rx: Mutex<Option<mpsc::UnboundedReceiver<Bytes>>>,
}

#[pyfunction]
fn stream_channel(py: Python<'_>) -> PyResult<(Py<StreamWriter>, Py<StreamHandle>)> {
    let (tx, rx) = mpsc::unbounded_channel::<Bytes>();
    Ok((
        Py::new(
            py,
            StreamWriter {
                tx: Mutex::new(Some(tx)),
            },
        )?,
        Py::new(
            py,
            StreamHandle {
                rx: Mutex::new(Some(rx)),
            },
        )?,
    ))
}

fn bytes_like(obj: &Bound<'_, PyAny>) -> Result<Vec<u8>, String> {
    if let Ok(b) = obj.cast::<PyBytes>() {
        Ok(b.as_bytes().to_vec())
    } else if let Ok(s) = obj.extract::<String>() {
        Ok(s.into_bytes())
    } else {
        Err("expected bytes or str in handler response".to_string())
    }
}

fn parse_response(val: &Bound<'_, PyAny>) -> Result<RawResponse, String> {
    let status: u16 = val
        .get_item(0)
        .and_then(|v| v.extract())
        .map_err(|e| format!("invalid status: {e}"))?;
    let headers_obj = val.get_item(1).map_err(|e| format!("invalid headers: {e}"))?;
    let body_obj = val.get_item(2).map_err(|e| format!("invalid body: {e}"))?;
    let body = if let Ok(handle) = body_obj.cast::<StreamHandle>() {
        let rx = handle
            .borrow()
            .rx
            .lock()
            .map_err(|_| "stream lock poisoned".to_string())?
            .take()
            .ok_or_else(|| "stream handle already consumed".to_string())?;
        RawBody::Stream(rx)
    } else {
        RawBody::Full(bytes_like(&body_obj)?)
    };
    let mut headers = Vec::new();
    for item in headers_obj
        .try_iter()
        .map_err(|e| format!("headers not iterable: {e}"))?
    {
        let item = item.map_err(|e| format!("invalid header entry: {e}"))?;
        let k = bytes_like(
            &item
                .get_item(0)
                .map_err(|e| format!("invalid header key: {e}"))?,
        )?;
        let v = bytes_like(
            &item
                .get_item(1)
                .map_err(|e| format!("invalid header value: {e}"))?,
        )?;
        headers.push((k, v));
    }
    Ok(RawResponse {
        status,
        headers,
        body,
    })
}

// ---------------------------------------------------------------------------
// Async bridge: tokio task <-> Python asyncio event loop
// ---------------------------------------------------------------------------

struct AppState {
    dispatcher: Py<PyAny>,
    ws_dispatcher: Py<PyAny>,
    loop_py: Py<PyAny>,
    run_coroutine_threadsafe: Py<PyAny>,
}

#[pyclass(module = "fastapi_rs._core")]
struct DoneCallback {
    tx: Mutex<Option<oneshot::Sender<RawResponse>>>,
}

#[pymethods]
impl DoneCallback {
    fn __call__(&self, py: Python<'_>, fut: &Bound<'_, PyAny>) -> PyResult<()> {
        let result = match fut.call_method0("result") {
            Ok(val) => match parse_response(&val) {
                Ok(r) => r,
                Err(e) => {
                    eprintln!("[fastapi-rs] failed to decode handler response: {e}");
                    RawResponse::internal_error()
                }
            },
            Err(err) => {
                let _ = err.print(py);
                RawResponse::internal_error()
            }
        };
        if let Some(tx) = self.tx.lock().ok().and_then(|mut g| g.take()) {
            let _ = tx.send(result);
        }
        Ok(())
    }
}

async fn call_python(state: Arc<AppState>, native: NativeRequest) -> Result<RawResponse, String> {
    let (tx, rx) = oneshot::channel::<RawResponse>();
    Python::attach(|py| -> PyResult<()> {
        let py_req = Py::new(py, native)?;
        let coro = state.dispatcher.call1(py, (py_req,))?;
        let cb = Py::new(
            py,
            DoneCallback {
                tx: Mutex::new(Some(tx)),
            },
        )?;
        let loop_bound = state.loop_py.bind(py);
        let cfut = state
            .run_coroutine_threadsafe
            .call1(py, (coro, loop_bound))?;
        cfut.call_method1(py, "add_done_callback", (cb,))?;
        Ok(())
    })
    .map_err(|e| format!("failed to schedule Python dispatcher: {e}"))?;
    rx.await.map_err(|_| "Python dispatcher dropped".to_string())
}

// ---------------------------------------------------------------------------
// WebSocket bridge: axum WebSocket <-> Python WebSocket wrapper
// ---------------------------------------------------------------------------

enum WsCommand {
    Text(String),
    Binary(Vec<u8>),
    Close(u16, String),
    Ping(Vec<u8>),
}

struct WsBridge {
    out_tx: mpsc::UnboundedSender<WsCommand>,
    callback: Mutex<Option<Py<PyAny>>>,
    ready_tx: Mutex<Option<oneshot::Sender<()>>>,
}

#[pyclass(module = "fastapi_rs._core")]
struct NativeWebSocket {
    bridge: Arc<WsBridge>,
}

#[pymethods]
impl NativeWebSocket {
    /// Called once by the Python WebSocket wrapper from the event loop thread.
    fn set_callback(&self, cb: Py<PyAny>) {
        if let Ok(mut slot) = self.bridge.callback.lock() {
            *slot = Some(cb);
        }
        if let Some(tx) = self.bridge.ready_tx.lock().ok().and_then(|mut g| g.take()) {
            let _ = tx.send(());
        }
    }

    fn send_text(&self, text: String) -> PyResult<()> {
        self.bridge
            .out_tx
            .send(WsCommand::Text(text))
            .map_err(|_| PyRuntimeError::new_err("WebSocket is closed"))
    }

    fn send_bytes(&self, data: Vec<u8>) -> PyResult<()> {
        self.bridge
            .out_tx
            .send(WsCommand::Binary(data))
            .map_err(|_| PyRuntimeError::new_err("WebSocket is closed"))
    }

    fn close(&self, code: u16, reason: String) -> PyResult<()> {
        let _ = self.bridge.out_tx.send(WsCommand::Close(code, reason));
        Ok(())
    }

    fn ping(&self, data: Vec<u8>) -> PyResult<()> {
        self.bridge
            .out_tx
            .send(WsCommand::Ping(data))
            .map_err(|_| PyRuntimeError::new_err("WebSocket is closed"))
    }
}

#[pyclass(module = "fastapi_rs._core")]
struct WsDoneCallback {
    tx: Mutex<Option<oneshot::Sender<()>>>,
}

#[pymethods]
impl WsDoneCallback {
    fn __call__(&self, py: Python<'_>, fut: &Bound<'_, PyAny>) -> PyResult<()> {
        if let Err(err) = fut.call_method0("result") {
            let _ = err.print(py);
        }
        if let Some(tx) = self.tx.lock().ok().and_then(|mut g| g.take()) {
            let _ = tx.send(());
        }
        Ok(())
    }
}

fn ws_emit_text(cb: &Py<PyAny>, text: String) {
    Python::attach(|py| {
        if let Err(e) = cb.call1(py, (1i32, text)) {
            eprintln!("[fastapi-rs] websocket callback error: {e}");
        }
    });
}

fn ws_emit_binary(cb: &Py<PyAny>, data: Vec<u8>) {
    Python::attach(|py| {
        let bytes = PyBytes::new(py, &data);
        if let Err(e) = cb.call1(py, (2i32, bytes)) {
            eprintln!("[fastapi-rs] websocket callback error: {e}");
        }
    });
}

fn ws_emit_close(cb: &Py<PyAny>, code: u16, reason: String) {
    Python::attach(|py| {
        if let Err(e) = cb.call1(py, (3i32, code as i32, reason)) {
            eprintln!("[fastapi-rs] websocket callback error: {e}");
        }
    });
}

fn truncate_ws_reason(reason: &str) -> String {
    let mut out = String::new();
    for ch in reason.chars() {
        if out.len() + ch.len_utf8() > 123 {
            break;
        }
        out.push(ch);
    }
    out
}

fn parse_query_pairs(query: Option<&str>) -> Vec<(String, String)> {
    match query {
        Some(q) => form_urlencoded::parse(q.as_bytes())
            .map(|(k, v)| (k.into_owned(), v.into_owned()))
            .collect(),
        None => Vec::new(),
    }
}

fn collect_headers(headers: &HeaderMap) -> Vec<(String, String)> {
    headers
        .iter()
        .map(|(k, v)| {
            (
                k.as_str().to_string(),
                String::from_utf8_lossy(v.as_bytes()).into_owned(),
            )
        })
        .collect()
}

async fn run_ws_connection(state: Arc<AppState>, native: NativeRequest, socket: WebSocket) {
    let (mut sink, mut stream) = socket.split();
    let (out_tx, mut out_rx) = mpsc::unbounded_channel::<WsCommand>();
    let (ready_tx, ready_rx) = oneshot::channel::<()>();
    let bridge = Arc::new(WsBridge {
        out_tx,
        callback: Mutex::new(None),
        ready_tx: Mutex::new(Some(ready_tx)),
    });
    let (done_tx, mut done_rx) = oneshot::channel::<()>();

    let scheduled = Python::attach(|py| -> PyResult<()> {
        let py_req = Py::new(py, native)?;
        let py_ws = Py::new(
            py,
            NativeWebSocket {
                bridge: bridge.clone(),
            },
        )?;
        let coro = state.ws_dispatcher.call1(py, (py_req, py_ws))?;
        let cb = Py::new(
            py,
            WsDoneCallback {
                tx: Mutex::new(Some(done_tx)),
            },
        )?;
        let cfut = state
            .run_coroutine_threadsafe
            .call1(py, (coro, state.loop_py.bind(py)))?;
        cfut.call_method1(py, "add_done_callback", (cb,))?;
        Ok(())
    });
    if let Err(err) = scheduled {
        eprintln!("[fastapi-rs] failed to start websocket handler: {err}");
        let _ = sink.send(Message::Close(None)).await;
        return;
    }

    // Wait until the Python WebSocket wrapper registers its event callback.
    if ready_rx.await.is_err() {
        let _ = sink.send(Message::Close(None)).await;
        return;
    }
    let callback: Option<Py<PyAny>> = {
        let guard = bridge.callback.lock().ok();
        guard.and_then(|g| {
            g.as_ref()
                .map(|cb| Python::attach(|py| cb.clone_ref(py)))
        })
    };

    let mut stream_open = true;
    let mut py_done = false;

    loop {
        tokio::select! {
            _ = &mut done_rx => {
                py_done = true;
                break;
            }
            cmd = out_rx.recv() => {
                match cmd {
                    Some(WsCommand::Text(t)) => {
                        if sink.send(Message::Text(t.into())).await.is_err() {
                            if let Some(cb) = &callback {
                                ws_emit_close(cb, 1006, String::new());
                            }
                            break;
                        }
                    }
                    Some(WsCommand::Binary(b)) => {
                        if sink.send(Message::Binary(b.into())).await.is_err() {
                            if let Some(cb) = &callback {
                                ws_emit_close(cb, 1006, String::new());
                            }
                            break;
                        }
                    }
                    Some(WsCommand::Ping(d)) => {
                        if sink.send(Message::Ping(d.into())).await.is_err() {
                            break;
                        }
                    }
                    Some(WsCommand::Close(code, reason)) => {
                        let reason = truncate_ws_reason(&reason);
                        let _ = sink
                            .send(Message::Close(Some(CloseFrame { code, reason: reason.into() })))
                            .await;
                        let _ = sink.close().await;
                        break;
                    }
                    None => break,
                }
            }
            msg = stream.next(), if stream_open => {
                match msg {
                    Some(Ok(Message::Text(t))) => {
                        if let Some(cb) = &callback {
                            ws_emit_text(cb, t.to_string());
                        }
                    }
                    Some(Ok(Message::Binary(b))) => {
                        if let Some(cb) = &callback {
                            ws_emit_binary(cb, b.to_vec());
                        }
                    }
                    Some(Ok(Message::Ping(d))) => {
                        let _ = sink.send(Message::Pong(d)).await;
                    }
                    Some(Ok(Message::Pong(_))) => {}
                    Some(Ok(Message::Close(frame))) => {
                        let (code, reason) = match &frame {
                            Some(f) => (f.code, f.reason.to_string()),
                            None => (1005u16, String::new()),
                        };
                        if let Some(cb) = &callback {
                            ws_emit_close(cb, code, reason);
                        }
                        let _ = sink.send(Message::Close(frame)).await;
                        let _ = sink.close().await;
                        stream_open = false;
                        break;
                    }
                    Some(Err(_)) | None => {
                        if let Some(cb) = &callback {
                            ws_emit_close(cb, 1006, String::new());
                        }
                        stream_open = false;
                        break;
                    }
                }
            }
        }
    }

    if py_done {
        // The Python handler returned. Flush every queued command (the final
        // messages and possibly a custom close code) before closing the socket.
        while let Ok(cmd) = out_rx.try_recv() {
            match cmd {
                WsCommand::Text(t) => {
                    let _ = sink.send(Message::Text(t.into())).await;
                }
                WsCommand::Binary(b) => {
                    let _ = sink.send(Message::Binary(b.into())).await;
                }
                WsCommand::Ping(d) => {
                    let _ = sink.send(Message::Ping(d.into())).await;
                }
                WsCommand::Close(code, reason) => {
                    let reason = truncate_ws_reason(&reason);
                    let _ = sink
                        .send(Message::Close(Some(CloseFrame { code, reason: reason.into() })))
                        .await;
                    let _ = sink.close().await;
                    return;
                }
            }
        }
        if stream_open {
            let _ = sink
                .send(Message::Close(Some(CloseFrame { code: 1000, reason: "".into() })))
                .await;
            let _ = sink.close().await;
        }
        return;
    }

    // Let the Python handler react to the close and run dependency cleanup.
    let _ = tokio::time::timeout(Duration::from_secs(5), &mut done_rx).await;
}

async fn handle_ws(
    state: Arc<AppState>,
    route_id: u32,
    path_params: HashMap<String, String>,
    addr: SocketAddr,
    ws: WebSocketUpgrade,
    req: AxumRequest,
) -> AxumResponse {
    let (parts, _body) = req.into_parts();
    let native = NativeRequest {
        route_id,
        method: parts.method.as_str().to_string(),
        path: parts.uri.path().to_string(),
        query_string: parts.uri.query().unwrap_or("").to_string(),
        query_pairs: parse_query_pairs(parts.uri.query()),
        headers: collect_headers(&parts.headers),
        path_params,
        body: Bytes::new(),
        client_host: Some(addr.ip().to_string()),
        client_port: Some(addr.port()),
    };
    ws.on_upgrade(move |socket| async move {
        run_ws_connection(state, native, socket).await;
    })
}

// ---------------------------------------------------------------------------
// Request handling
// ---------------------------------------------------------------------------

fn build_response(raw: RawResponse) -> AxumResponse {
    let status = StatusCode::from_u16(raw.status).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR);
    let mut headers = HeaderMap::new();
    for (k, v) in raw.headers {
        if let (Ok(name), Ok(value)) = (HeaderName::from_bytes(&k), HeaderValue::from_bytes(&v)) {
            headers.append(name, value);
        }
    }
    let body = match raw.body {
        RawBody::Full(bytes) => Body::from(bytes),
        RawBody::Stream(rx) => {
            let stream = futures_util::stream::unfold(rx, |mut rx| async move {
                rx.recv()
                    .await
                    .map(|chunk| (Ok::<Bytes, std::convert::Infallible>(chunk), rx))
            });
            Body::from_stream(stream)
        }
    };
    let mut resp = AxumResponse::new(body);
    *resp.status_mut() = status;
    *resp.headers_mut() = headers;
    resp
}

async fn handle_request(
    state: Arc<AppState>,
    route_id: u32,
    path_params: HashMap<String, String>,
    addr: SocketAddr,
    req: AxumRequest,
) -> AxumResponse {
    let (parts, body) = req.into_parts();
    let bytes = match axum::body::to_bytes(body, MAX_BODY_BYTES).await {
        Ok(b) => b,
        Err(_) => {
            return build_response(RawResponse {
                status: 413,
                headers: vec![(b"content-type".to_vec(), b"application/json".to_vec())],
                body: RawBody::Full(b"{\"detail\":\"Request Entity Too Large\"}".to_vec()),
            })
        }
    };
    let path = parts.uri.path().to_string();
    let query_string = parts.uri.query().unwrap_or("").to_string();
    let query_pairs: Vec<(String, String)> = match parts.uri.query() {
        Some(q) => form_urlencoded::parse(q.as_bytes())
            .map(|(k, v)| (k.into_owned(), v.into_owned()))
            .collect(),
        None => Vec::new(),
    };
    let headers: Vec<(String, String)> = parts
        .headers
        .iter()
        .map(|(k, v)| {
            (
                k.as_str().to_string(),
                String::from_utf8_lossy(v.as_bytes()).into_owned(),
            )
        })
        .collect();

    let native = NativeRequest {
        route_id,
        method: parts.method.as_str().to_string(),
        path,
        query_string,
        query_pairs,
        headers,
        path_params,
        body: bytes,
        client_host: Some(addr.ip().to_string()),
        client_port: Some(addr.port()),
    };

    match call_python(state, native).await {
        Ok(raw) => build_response(raw),
        Err(err) => {
            eprintln!("[fastapi-rs] error: {err}");
            build_response(RawResponse::internal_error())
        }
    }
}

// ---------------------------------------------------------------------------
// Router building
// ---------------------------------------------------------------------------

fn method_filter(method: &str) -> Result<MethodFilter, String> {
    match method.to_ascii_uppercase().as_str() {
        "GET" => Ok(MethodFilter::GET),
        "POST" => Ok(MethodFilter::POST),
        "PUT" => Ok(MethodFilter::PUT),
        "DELETE" => Ok(MethodFilter::DELETE),
        "PATCH" => Ok(MethodFilter::PATCH),
        "HEAD" => Ok(MethodFilter::HEAD),
        "OPTIONS" => Ok(MethodFilter::OPTIONS),
        "TRACE" => Ok(MethodFilter::TRACE),
        other => Err(format!("unsupported HTTP method: {other}")),
    }
}

/// Convert FastAPI path syntax (`/items/{id:int}`, `/files/{path:path}`)
/// into axum/matchit syntax (`/items/{id}`, `/files/{*path}`).
fn to_axum_path(path: &str) -> Result<String, String> {
    let mut out = String::with_capacity(path.len() + 4);
    let mut chars = path.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '{' {
            let mut inner = String::new();
            let mut closed = false;
            for c2 in chars.by_ref() {
                if c2 == '}' {
                    closed = true;
                    break;
                }
                inner.push(c2);
            }
            if !closed || inner.is_empty() {
                return Err(format!("invalid path template: {path}"));
            }
            let (name, converter) = match inner.split_once(':') {
                Some((n, c)) => (n.trim(), Some(c.trim())),
                None => (inner.trim(), None),
            };
            if name.is_empty() {
                return Err(format!("invalid path template: {path}"));
            }
            match converter {
                Some("path") => out.push_str(&format!("{{*{name}}}")),
                _ => out.push_str(&format!("{{{name}}}")),
            }
        } else if c == '}' {
            return Err(format!("invalid path template: {path}"));
        } else {
            out.push(c);
        }
    }
    Ok(out)
}

type StaticRoute = (String, String, u16, Vec<(Vec<u8>, Vec<u8>)>, Vec<u8>);

fn json_error_response(status: StatusCode, body: &'static [u8]) -> AxumResponse {
    let mut resp = AxumResponse::new(Body::from(body));
    *resp.status_mut() = status;
    resp.headers_mut().insert(
        HeaderName::from_static("content-type"),
        HeaderValue::from_static("application/json"),
    );
    resp
}

async fn handle_method_fallback(
    state: Arc<AppState>,
    addr: SocketAddr,
    req: AxumRequest,
) -> AxumResponse {
    if req.method() != axum::http::Method::OPTIONS
        || !req.headers().contains_key("access-control-request-method")
    {
        return method_not_allowed_handler().await;
    }
    let (parts, _body) = req.into_parts();
    let path = parts.uri.path().to_string();
    let query_string = parts.uri.query().unwrap_or("").to_string();
    let query_pairs = parse_query_pairs(Some(query_string.as_str()));
    let headers = collect_headers(&parts.headers);
    let native = NativeRequest {
        route_id: u32::MAX,
        method: parts.method.as_str().to_string(),
        path,
        query_string,
        query_pairs,
        headers,
        path_params: HashMap::new(),
        body: Bytes::new(),
        client_host: Some(addr.ip().to_string()),
        client_port: Some(addr.port()),
    };
    match call_python(state, native).await {
        Ok(raw) => build_response(raw),
        Err(err) => {
            eprintln!("[fastapi-rs] error: {err}");
            build_response(RawResponse::internal_error())
        }
    }
}

async fn not_found_handler() -> AxumResponse {
    json_error_response(StatusCode::NOT_FOUND, b"{\"detail\":\"Not Found\"}")
}

async fn method_not_allowed_handler() -> AxumResponse {
    json_error_response(StatusCode::METHOD_NOT_ALLOWED, b"{\"detail\":\"Method Not Allowed\"}")
}

fn build_router(
    dispatcher: Py<PyAny>,
    ws_dispatcher: Py<PyAny>,
    loop_py: Py<PyAny>,
    run_coroutine_threadsafe: Py<PyAny>,
    routes: Vec<(String, String, u32)>,
    ws_routes: Vec<(String, u32)>,
    static_routes: Vec<StaticRoute>,
) -> Result<Router, String> {
    let state = Arc::new(AppState {
        dispatcher,
        ws_dispatcher,
        loop_py,
        run_coroutine_threadsafe,
    });

    let mut method_routers: HashMap<String, MethodRouter<Arc<AppState>>> = HashMap::new();

    for (method, path, route_id) in routes {
        let axum_path = to_axum_path(&path)?;
        let filter = method_filter(&method)?;
        let handler = move |Path(path_params): Path<HashMap<String, String>>,
                            State(state): State<Arc<AppState>>,
                            ConnectInfo(addr): ConnectInfo<SocketAddr>,
                            req: AxumRequest| async move {
            handle_request(state, route_id, path_params, addr, req).await
        };
        match method_routers.entry(axum_path) {
            Entry::Occupied(mut e) => {
                let old = std::mem::replace(e.get_mut(), MethodRouter::new());
                *e.get_mut() = old.on(filter, handler);
            }
            Entry::Vacant(e) => {
                e.insert(MethodRouter::new().on(filter, handler));
            }
        }
    }

    for (method, path, status, headers, body) in static_routes {
        let axum_path = to_axum_path(&path)?;
        let filter = method_filter(&method)?;
        let status = StatusCode::from_u16(status).map_err(|_| format!("bad status code {status}"))?;
        let mut header_map = HeaderMap::new();
        for (k, v) in headers {
            let name = HeaderName::from_bytes(&k).map_err(|_| "invalid static header name")?;
            let value = HeaderValue::from_bytes(&v).map_err(|_| "invalid static header value")?;
            header_map.append(name, value);
        }
        let prepared = Arc::new((status, header_map, Bytes::from(body)));
        let handler = move |State(_state): State<Arc<AppState>>| {
            let prepared = prepared.clone();
            async move {
                let (status, headers, body) = prepared.as_ref();
                let mut resp = AxumResponse::new(Body::from(body.clone()));
                *resp.status_mut() = *status;
                *resp.headers_mut() = headers.clone();
                resp
            }
        };
        match method_routers.entry(axum_path) {
            Entry::Occupied(mut e) => {
                let old = std::mem::replace(e.get_mut(), MethodRouter::new());
                *e.get_mut() = old.on(filter, handler);
            }
            Entry::Vacant(e) => {
                e.insert(MethodRouter::new().on(filter, handler));
            }
        }
    }

    let mut router = Router::<Arc<AppState>>::new();
    for (path, mr) in method_routers {
        let mr = mr.fallback(
            |State(state): State<Arc<AppState>>,
             ConnectInfo(addr): ConnectInfo<SocketAddr>,
             req: AxumRequest| async move { handle_method_fallback(state, addr, req).await },
        );
        router = router.route(&path, mr);
    }
    for (path, ws_id) in ws_routes {
        let axum_path = to_axum_path(&path)?;
        let handler = move |Path(path_params): Path<HashMap<String, String>>,
                            State(state): State<Arc<AppState>>,
                            ConnectInfo(addr): ConnectInfo<SocketAddr>,
                            ws: WebSocketUpgrade,
                            req: AxumRequest| async move {
            handle_ws(state, ws_id, path_params, addr, ws, req).await
        };
        router = router.route(&axum_path, axum::routing::get(handler));
    }
    router = router
        .fallback(not_found_handler)
        .method_not_allowed_fallback(method_not_allowed_handler);
    Ok(router.with_state(state))
}

// ---------------------------------------------------------------------------
// Server lifecycle
// ---------------------------------------------------------------------------

#[pyclass(module = "fastapi_rs._core")]
struct ServerHandle {
    shutdown_tx: Mutex<Option<oneshot::Sender<()>>>,
    runtime: Mutex<Option<Runtime>>,
    port: u16,
}

#[pymethods]
impl ServerHandle {
    #[getter]
    fn port(&self) -> u16 {
        self.port
    }

    fn shutdown(&self, py: Python<'_>) {
        if let Some(tx) = self.shutdown_tx.lock().ok().and_then(|mut g| g.take()) {
            let _ = tx.send(());
        }
        let rt = self.runtime.lock().ok().and_then(|mut g| g.take());
        if let Some(rt) = rt {
            py.detach(move || {
                rt.shutdown_timeout(Duration::from_secs(2));
            });
        }
    }
}

fn bind_listener(host: &str, port: u16, reuse_port: bool) -> std::io::Result<std::net::TcpListener> {
    if !reuse_port {
        let listener = std::net::TcpListener::bind((host, port))?;
        listener.set_nonblocking(true)?;
        return Ok(listener);
    }

    use std::net::ToSocketAddrs;
    use socket2::{Domain, Protocol, Socket, Type};

    let addr = (host, port)
        .to_socket_addrs()?
        .next()
        .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::InvalidInput, "could not resolve host"))?;
    let socket = Socket::new(Domain::for_address(addr), Type::STREAM, Some(Protocol::TCP))?;
    socket.set_reuse_address(true)?;
    #[cfg(unix)]
    socket.set_reuse_port(true)?;
    socket.bind(&addr.into())?;
    socket.listen(1024)?;
    socket.set_nonblocking(true)?;
    Ok(socket.into())
}

#[pyclass(module = "fastapi_rs._core", frozen)]
struct BoundListener {
    listener: std::net::TcpListener,
    port: u16,
}

#[pymethods]
impl BoundListener {
    #[getter]
    fn port(&self) -> u16 {
        self.port
    }
}

/// Create a listening socket in the parent process. Workers forked afterwards
/// inherit the fd and clone it to accept from the same kernel queue.
#[pyfunction]
fn bind_socket(host: String, port: u16) -> PyResult<BoundListener> {
    let listener = std::net::TcpListener::bind((host.as_str(), port))
        .map_err(|e| PyRuntimeError::new_err(format!("failed to bind {host}:{port}: {e}")))?;
    listener
        .set_nonblocking(true)
        .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
    let local_port = listener
        .local_addr()
        .map_err(|e| PyRuntimeError::new_err(e.to_string()))?
        .port();
    Ok(BoundListener {
        listener,
        port: local_port,
    })
}

#[pyfunction]
fn start_server(
    py: Python<'_>,
    dispatcher: Py<PyAny>,
    loop_py: Py<PyAny>,
    routes: Vec<(String, String, u32)>,
    static_routes: Vec<StaticRoute>,
    host: String,
    port: u16,
    reuse_port: bool,
    listener: Option<Py<BoundListener>>,
    ws_dispatcher: Py<PyAny>,
    ws_routes: Vec<(String, u32)>,
) -> PyResult<ServerHandle> {
    let asyncio = py.import("asyncio")?;
    let run_coroutine_threadsafe: Py<PyAny> = asyncio.getattr("run_coroutine_threadsafe")?.unbind();

    let (std_listener, local_port) = if let Some(bound) = listener {
        let bl = bound.borrow(py);
        let dup = bl
            .listener
            .try_clone()
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
        dup.set_nonblocking(true)
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
        (dup, bl.port)
    } else {
        let listener = bind_listener(&host, port, reuse_port)
            .map_err(|e| PyRuntimeError::new_err(format!("failed to bind {host}:{port}: {e}")))?;
        let local_port = listener
            .local_addr()
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?
            .port();
        (listener, local_port)
    };

    let router = std::panic::catch_unwind(AssertUnwindSafe(|| {
        build_router(
            dispatcher,
            ws_dispatcher,
            loop_py,
            run_coroutine_threadsafe,
            routes,
            ws_routes,
            static_routes,
        )
    }))
    .map_err(|_| PyRuntimeError::new_err("failed to build router (conflicting routes)"))?
    .map_err(PyRuntimeError::new_err)?;

    let rt = tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .thread_name("fastapi-rs")
        .build()
        .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;

    let (tx, rx) = oneshot::channel::<()>();
    {
        let _guard = rt.enter();
        let listener = tokio::net::TcpListener::from_std(std_listener)
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
        rt.spawn(async move {
            let app = router.into_make_service_with_connect_info::<SocketAddr>();
            if let Err(e) = axum::serve(listener, app)
                .with_graceful_shutdown(async move {
                    let _ = rx.await;
                })
                .await
            {
                eprintln!("[fastapi-rs] server error: {e}");
            }
        });
    }

    Ok(ServerHandle {
        shutdown_tx: Mutex::new(Some(tx)),
        runtime: Mutex::new(Some(rt)),
        port: local_port,
    })
}

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeRequest>()?;
    m.add_class::<ServerHandle>()?;
    m.add_class::<DoneCallback>()?;
    m.add_class::<BoundListener>()?;
    m.add_class::<NativeWebSocket>()?;
    m.add_class::<WsDoneCallback>()?;
    m.add_class::<StreamWriter>()?;
    m.add_class::<StreamHandle>()?;
    m.add_function(wrap_pyfunction!(start_server, m)?)?;
    m.add_function(wrap_pyfunction!(stream_channel, m)?)?;
    m.add_function(wrap_pyfunction!(bind_socket, m)?)?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
