//! A tiny customer-support bot (sample project for the pipelens importer).

mod bot;
mod faq;
mod handlers;
mod llm;
mod tools;

use bot::Bot;

/// Read a ticket from the command line, print the reply and exit.
#[tokio::main]
async fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let text = if args.is_empty() {
        "Where is my order 1234?".to_string()
    } else {
        args.join(" ")
    };
    let bot = Bot::new();
    match bot.handle_ticket(&text).await {
        Ok(reply) => println!("{reply}"),
        Err(error) => {
            eprintln!("error: {error}");
            std::process::exit(1);
        }
    }
}
