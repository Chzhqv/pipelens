//! Stand-in for async-openai: the chat API answers a category from keywords. No network, no key.

use serde_json::{json, DeserializeOwned, Value};
use std::marker::PhantomData;

pub mod config {
    #[derive(Clone, Debug, Default)]
    pub struct OpenAIConfig;

    impl OpenAIConfig {
        pub fn new() -> Self {
            OpenAIConfig
        }
    }
}

pub mod error {
    #[derive(Debug)]
    pub struct OpenAIError(pub String);

    impl std::fmt::Display for OpenAIError {
        fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            f.write_str(&self.0)
        }
    }

    impl std::error::Error for OpenAIError {}
}

#[derive(Clone, Debug, Default)]
pub struct Client<C> {
    config: C,
}

impl Client<config::OpenAIConfig> {
    pub fn new() -> Self {
        Client { config: config::OpenAIConfig }
    }
}

impl<C> Client<C> {
    pub fn with_config(config: C) -> Self {
        Client { config }
    }
    pub fn config(&self) -> &C {
        &self.config
    }
    pub fn chat(&self) -> Chat<'_, C> {
        Chat { _client: PhantomData }
    }
}

pub struct Chat<'c, C> {
    _client: PhantomData<&'c Client<C>>,
}

fn category(text: &str) -> &'static str {
    let text = text.to_lowercase();
    if text.contains("order") {
        "shipping"
    } else if ["bill", "invoice", "charge", "refund"].iter().any(|w| text.contains(w)) {
        "billing"
    } else {
        "other"
    }
}

impl<C> Chat<'_, C> {
    /// "Bring your own types": any request that converts into JSON, any answer type.
    pub async fn create_byot<I: Into<Value>, O: DeserializeOwned>(&self, request: I) -> Result<O, error::OpenAIError> {
        let request: Value = request.into();
        let mut user = String::new();
        for message in request["messages"].as_array().into_iter().flatten() {
            if message["role"].as_str() == Some("user") {
                user.push_str(message["content"].as_str().unwrap_or_default());
            }
        }
        let answer = json!({
            "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": category(&user)}}],
        });
        O::from_value(answer).map_err(|e| error::OpenAIError(e.0))
    }
}
