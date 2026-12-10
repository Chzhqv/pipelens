//! Edge cases for the Rust recorder tests. `fixture <mode> [n]`.

mod parts;

use std::future::Future;
use std::pin::Pin;
use std::task::{Context, Poll, Waker};

/// Runs a future to its end on this thread (std only).
fn block_on<F: Future>(future: F) -> F::Output {
    let mut future = Box::pin(future);
    let mut context = Context::from_waker(Waker::noop());
    loop {
        if let Poll::Ready(value) = future.as_mut().poll(&mut context) {
            return value;
        }
    }
}

/// Polls two futures in turn until both are done.
async fn join(a: Pin<Box<dyn Future<Output = u32>>>, b: Pin<Box<dyn Future<Output = u32>>>) -> u32 {
    let (mut a, mut b) = (Some(a), Some(b));
    let mut total = 0;
    std::future::poll_fn(|cx| {
        for slot in [&mut a, &mut b] {
            if let Some(future) = slot {
                if let Poll::Ready(value) = future.as_mut().poll(cx) {
                    total += value;
                    *slot = None;
                }
            }
        }
        if a.is_none() && b.is_none() { Poll::Ready(total) } else { Poll::Pending }
    })
    .await
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let n: u32 = args.get(1).and_then(|v| v.parse().ok()).unwrap_or(3);
    match args.first().map(String::as_str).unwrap_or("order") {
        "order" => order(),
        "loop" => println!("{}", parts::looping(n)),
        "deep" => println!("{}", parts::down(n)),
        "sleep" => parts::sleep_forever(),
        "env" => parts::report_env(),
        "secret" => eprintln!("using {}", std::env::var("REC_TEST_SECRET").unwrap_or_default()),
        other => eprintln!("unknown mode {other}"),
    }
}

fn order() {
    let shop = parts::Shop::new(2);
    shop.sell(3);
    parts::greet(&shop);
    println!("{}", parts::biggest(&[1, 5, 2]) + parts::SEVEN);
    let total = block_on(join(Box::pin(parts::step(3)), Box::pin(parts::step(1))));
    let caught = std::panic::catch_unwind(parts::may_panic).is_err();
    let worker = std::thread::spawn(parts::on_thread).join().unwrap();
    println!("{total} {caught} {worker}");
}
