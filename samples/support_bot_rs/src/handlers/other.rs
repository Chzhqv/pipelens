//! Anything else.

use super::Handler;
use crate::bot::{Bot, Error};
use crate::llm::answer::build_reply;

/// Answers everything the other handlers do not.
pub struct Other;

impl Handler for Other {
    async fn handle(&self, bot: &Bot, text: &str) -> Result<String, Error> {
        build_reply(&bot.http, text, "").await
    }
}
