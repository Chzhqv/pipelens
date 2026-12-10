//! Write the reply to the customer, with a plain HTTP call to the model API.

use serde_json::{json, Value};

use crate::bot::Error;
use crate::faq;

const MESSAGES_URL: &str = "https://api.anthropic.com/v1/messages";

/// Answer a question using the FAQ and any extra context.
pub async fn build_reply(http: &reqwest::Client, question: &str, context: &str) -> Result<String, Error> {
    let facts = faq::search(question).join("\n");
    let key = std::env::var("ANTHROPIC_API_KEY").unwrap_or_default();
    let body = json!({
        "model": "claude-haiku-5-5",
        "max_tokens": 300,
        "system": "You are a friendly support agent. Use only the facts given.",
        "messages": [{"role": "user", "content": format!("{facts}\n{context}\n\n{question}")}],
    });
    let response: Value = http
        .post(MESSAGES_URL)
        .header("x-api-key", key)
        .header("anthropic-version", "2023-06-01")
        .json(&body)
        .send()
        .await?
        .json()
        .await?;
    Ok(response["content"][0]["text"].as_str().unwrap_or_default().to_string())
}
