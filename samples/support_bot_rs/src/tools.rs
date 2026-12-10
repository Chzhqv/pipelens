//! Calls to other services.

use serde_json::Value;

use crate::bot::Error;

const ORDER_API: &str = "https://orders.example.com/orders/";

/// Pick the first number out of a ticket.
pub fn find_order_id(text: &str) -> Option<String> {
    let digits: String = text
        .chars()
        .skip_while(|c| !c.is_ascii_digit())
        .take_while(|c| c.is_ascii_digit())
        .collect();
    if digits.is_empty() {
        None
    } else {
        Some(digits)
    }
}

/// Ask the order service where an order is.
pub async fn fetch_order_status(http: &reqwest::Client, order_id: &str) -> Result<String, Error> {
    let url = format!("{ORDER_API}{order_id}");
    let order: Value = http.get(&url).send().await?.error_for_status()?.json().await?;
    Ok(order["status"].as_str().unwrap_or("unknown").to_string())
}
