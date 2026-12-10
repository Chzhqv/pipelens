//! Billing questions.

use super::Handler;
use crate::bot::{Bot, Error};
use crate::llm::answer::build_reply;

/// Answers billing questions.
pub struct Billing;

impl Handler for Billing {
    async fn handle(&self, bot: &Bot, text: &str) -> Result<String, Error> {
        build_reply(&bot.http, text, "The customer asks about billing.").await
    }
}
