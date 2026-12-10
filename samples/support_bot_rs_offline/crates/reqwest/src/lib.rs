//! Stand-in for reqwest: nothing is sent. GET .../orders/<id> answers {"status": "shipped"};
//! POST .../v1/messages answers a fixed model reply built from the request; anything else fails.

use serde_json::{json, DeserializeOwned, Value};

#[derive(Debug)]
pub struct Error(String);

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for Error {}

#[derive(Clone, Debug, Default)]
pub struct Client;

impl Client {
    pub fn new() -> Self {
        Client
    }
    pub fn get<U: AsRef<str>>(&self, url: U) -> RequestBuilder {
        RequestBuilder { method: "GET", url: url.as_ref().to_string(), body: Value::Null }
    }
    pub fn post<U: AsRef<str>>(&self, url: U) -> RequestBuilder {
        RequestBuilder { method: "POST", url: url.as_ref().to_string(), body: Value::Null }
    }
}

pub struct RequestBuilder {
    method: &'static str,
    url: String,
    body: Value,
}

impl RequestBuilder {
    pub fn header<K: AsRef<str>, V: AsRef<str>>(self, _name: K, _value: V) -> Self {
        self
    }
    pub fn json(mut self, body: &Value) -> Self {
        self.body = body.clone();
        self
    }
    pub async fn send(self) -> Result<Response, Error> {
        let path = self.url.splitn(4, '/').nth(3).unwrap_or_default().to_string();
        if self.method == "GET" && path.starts_with("orders/") {
            return Ok(Response { status: 200, body: json!({"status": "shipped"}) });
        }
        if self.method == "POST" && path.ends_with("v1/messages") {
            let prompt = self.body["messages"][0]["content"].as_str().unwrap_or_default();
            let facts: Vec<&str> = prompt.lines().filter(|l| !l.trim().is_empty()).collect();
            let facts = if facts.len() > 1 { facts[..facts.len() - 1].join(" ") } else { "We will look into it.".to_string() };
            let text = format!("Thanks for writing in. {facts}");
            return Ok(Response { status: 200, body: json!({"type": "message", "content": [{"type": "text", "text": text}]}) });
        }
        Err(Error(format!("offline stand-in: no network ({} {})", self.method, path)))
    }
}

pub struct Response {
    status: u16,
    body: Value,
}

impl Response {
    pub fn status(&self) -> u16 {
        self.status
    }
    pub fn error_for_status(self) -> Result<Self, Error> {
        if self.status >= 400 { Err(Error(format!("status {}", self.status))) } else { Ok(self) }
    }
    pub async fn json<T: DeserializeOwned>(self) -> Result<T, Error> {
        T::from_value(self.body).map_err(|e| Error(e.0))
    }
    pub async fn text(self) -> Result<String, Error> {
        Ok(self.body.to_string())
    }
}
