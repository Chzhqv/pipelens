//! Decide what a ticket is about.

use async_openai::config::OpenAIConfig;
use async_openai::Client;
use serde_json::{json, Value};

use crate::bot::Error;

const CATEGORIES: [&str; 3] = ["billing", "shipping", "other"];

/// What a ticket is about.
#[derive(Clone, Copy, Debug)]
pub enum Category {
    Billing,
    Shipping,
    Other,
}

impl Category {
    /// Turn the model's reply into a known category.
    pub fn from_reply(reply: &str) -> Category {
        match reply.trim().trim_end_matches('.').to_lowercase().as_str() {
            "billing" => Category::Billing,
            "shipping" => Category::Shipping,
            _ => Category::Other,
        }
    }

    /// The category's name, as the model writes it.
    pub fn label(self) -> &'static str {
        match self {
            Category::Billing => "billing",
            Category::Shipping => "shipping",
            Category::Other => "other",
        }
    }
}

/// Ask a model which category a ticket belongs to.
pub async fn classify_ticket(client: &Client<OpenAIConfig>, text: &str) -> Result<Category, Error> {
    let request = json!({
        "model": "gpt-4o-mini",
        "temperature": 0,
        "messages": [
            {"role": "system", "content": format!("Reply with one word: {}", CATEGORIES.join(", "))},
            {"role": "user", "content": text},
        ],
    });
    let response: Value = client.chat().create_byot(request).await?;
    let reply = response["choices"][0]["message"]["content"].as_str().unwrap_or("other");
    Ok(Category::from_reply(reply))
}
