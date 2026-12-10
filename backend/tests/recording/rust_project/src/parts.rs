use std::future::Future;
use std::pin::Pin;
use std::task::{Context, Poll};

pub const SEVEN: u32 = seven();

pub struct Shop {
    price: u32,
}

impl Shop {
    pub fn new(price: u32) -> Shop {
        Shop { price }
    }

    pub fn sell(&self, n: u32) -> u32 {
        self.price * n
    }
}

pub trait Greet {
    fn name(&self) -> String;
    fn hello(&self) -> String {
        format!("hello {}", self.name())
    }
}

impl Greet for Shop {
    fn name(&self) -> String {
        "shop".to_string()
    }
}

pub fn greet(shop: &Shop) -> String {
    shop.hello()
}

pub fn biggest<T: Ord + Copy>(items: &[T]) -> T {
    *items.iter().max().unwrap()
}

const fn seven() -> u32 {
    7
}

/// Gives way `times` times before it is ready.
struct YieldNow(u32);

impl Future for YieldNow {
    type Output = ();
    fn poll(mut self: Pin<&mut Self>, _cx: &mut Context<'_>) -> Poll<()> {
        if self.0 == 0 {
            return Poll::Ready(());
        }
        self.0 -= 1;
        Poll::Pending
    }
}

pub async fn step(times: u32) -> u32 {
    YieldNow(times).await;
    inner(times)
}

fn inner(n: u32) -> u32 {
    n * 10
}

pub fn may_panic() {
    panic!("on purpose");
}

pub fn on_thread() -> u32 {
    inner(4)
}

fn tick(i: u32) -> u32 {
    i + 1
}

fn tock(i: u32) -> u32 {
    i.saturating_sub(1)
}

pub fn looping(n: u32) -> u32 {
    let mut total = 0;
    for i in 0..n {
        total += tick(i) + tock(i);
    }
    total
}

pub fn down(n: u32) -> u32 {
    if n == 0 { 0 } else { 1 + down(n - 1) }
}

pub fn sleep_forever() {
    let path = std::env::var("REC_TEST_PIDFILE").unwrap();
    std::fs::write(path, std::process::id().to_string()).unwrap();
    nap();
}

fn nap() {
    loop {
        std::thread::sleep(std::time::Duration::from_millis(100));
    }
}

pub fn report_env() {
    let mut names: Vec<String> = std::env::vars().map(|(name, _)| name).collect();
    names.sort();
    std::fs::write(std::env::var("REC_TEST_OUT").unwrap(), names.join("\n")).unwrap();
}
