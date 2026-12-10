//! The bot: one ticket in, one reply out.

use async_openai::config::OpenAIConfig;

use crate::handlers::route;
use crate::llm::classify::{classify_ticket, Category};

/// Any error, as text for the command line.
pub type Error = Box<dyn std::error::Error + Send + Sync>;

/// Holds the clients the bot talks through.
pub struct Bot {
    pub openai: async_openai::Client<OpenAIConfig>,
    pub http: reqwest::Client,
}

impl Bot {
    /// Make the clients. Keys come from environment variables.
    pub fn new() -> Self {
        Bot {
            openai: async_openai::Client::new(),
            http: reqwest::Client::new(),
        }
    }

    /// Classify one ticket and send it to the right handler.
    pub async fn handle_ticket(&self, text: &str) -> Result<String, Error> {
        let category = classify_ticket(&self.openai, text).await?;
        self.log(category, text);
        route(category, self, text).await
    }

    /// Note the decision on stderr.
    fn log(&self, category: Category, text: &str) {
        eprintln!("[{}] {}", category.label(), text);
    }
}
