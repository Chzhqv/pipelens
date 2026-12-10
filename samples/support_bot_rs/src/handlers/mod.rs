//! Pick a handler for each category.
//!
//! `route` matches the category to a handler type, and `run` calls it through the `Handler`
//! trait. Reading the code, a parser cannot tell which handler `run` calls, so the importer
//! shows that call as uncertain, with the three handlers as options.

mod billing;
mod other;
mod shipping;

use crate::bot::{Bot, Error};
use crate::llm::classify::Category;

/// Something that can answer one kind of ticket.
pub(crate) trait Handler {
    async fn handle(&self, bot: &Bot, text: &str) -> Result<String, Error>;
}

/// Run the handler that belongs to the category.
pub async fn route(category: Category, bot: &Bot, text: &str) -> Result<String, Error> {
    match category {
        Category::Billing => run(&billing::Billing, bot, text).await,
        Category::Shipping => run(&shipping::Shipping, bot, text).await,
        Category::Other => run(&other::Other, bot, text).await,
    }
}

/// Call one handler.
async fn run(handler: &impl Handler, bot: &Bot, text: &str) -> Result<String, Error> {
    handler.handle(bot, text).await
}
