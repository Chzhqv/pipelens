//! Shipping questions, with the live order status.

use super::Handler;
use crate::bot::{Bot, Error};
use crate::llm::answer::build_reply;
use crate::tools::{fetch_order_status, find_order_id};

/// Answers shipping questions.
pub struct Shipping;

impl Handler for Shipping {
    async fn handle(&self, bot: &Bot, text: &str) -> Result<String, Error> {
        let status = match find_order_id(text) {
            Some(order_id) => fetch_order_status(&bot.http, &order_id).await?,
            None => "unknown".to_string(),
        };
        build_reply(&bot.http, text, &format!("Order status: {status}")).await
    }
}
