use std::collections::HashMap;
use std::collections::hash_map::Entry;
use std::net::SocketAddr;
use std::panic::AssertUnwindSafe;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use axum::body::{Body, Bytes};
use axum::extract::{ConnectInfo, Path, Request as AxumRequest, State};
use axum::http::{HeaderMap, HeaderName, HeaderValue, StatusCode};
use axum::response::Response as AxumResponse;
use axum::routing::{MethodFilter, MethodRouter};
use axum::Router;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyList, PyModule};
use tokio::runtime::Runtime;
use tokio::sync::oneshot;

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

struct RawResponse {
    status: u16,
    headers: Vec<(Vec<u8>, Vec<u8>)>,
    body: Vec<u8>,
}

impl RawResponse {
    fn internal_error() -> Self {
        RawResponse {
            status: 500,
            headers: vec![(b"content-type".to_vec(), b"application/json".to_vec())],
            body: INTERNAL_ERROR_BODY.to_vec(),
        }
    }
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
    let body = bytes_like(&body_obj)?;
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
    let mut resp = AxumResponse::new(Body::from(raw.body));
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
                body: b"{\"detail\":\"Request Entity Too Large\"}".to_vec(),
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

async fn not_found_handler() -> AxumResponse {
    json_error_response(StatusCode::NOT_FOUND, b"{\"detail\":\"Not Found\"}")
}

async fn method_not_allowed_handler() -> AxumResponse {
    json_error_response(StatusCode::METHOD_NOT_ALLOWED, b"{\"detail\":\"Method Not Allowed\"}")
}

fn build_router(
    dispatcher: Py<PyAny>,
    loop_py: Py<PyAny>,
    run_coroutine_threadsafe: Py<PyAny>,
    routes: Vec<(String, String, u32)>,
    static_routes: Vec<StaticRoute>,
) -> Result<Router, String> {
    let state = Arc::new(AppState {
        dispatcher,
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
        router = router.route(&path, mr);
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
#[pyo3(signature = (dispatcher, loop_py, routes, static_routes, host, port, reuse_port=false, listener=None))]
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
            loop_py,
            run_coroutine_threadsafe,
            routes,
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
    m.add_function(wrap_pyfunction!(start_server, m)?)?;
    m.add_function(wrap_pyfunction!(bind_socket, m)?)?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
