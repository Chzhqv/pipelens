//! Edge cases for the Rust recorder trial (a fixture, built and run only by the trial). Std only.

use std::future::Future;
use std::pin::Pin;
use std::task::{Context, Poll, Wake, Waker};
use std::sync::Arc;

pub trait Greet {
    fn name(&self) -> String;
    fn greet(&self) -> String {
        format!("hi {}", self.name())
    }
}

pub struct A;

impl Greet for A {
    fn name(&self) -> String {
        "a".to_string()
    }
}

pub fn biggest<T: PartialOrd + Copy>(xs: &[T]) -> T {
    let mut best = xs[0];
    for &x in xs {
        if x > best {
            best = x;
        }
    }
    best
}

pub const fn square(x: u32) -> u32 {
    x * x
}

macro_rules! make_fn {
    ($name:ident) => {
        pub fn $name() -> u32 {
            7
        }
    };
}
make_fn!(seven);

pub fn outer() -> u32 {
    fn inner() -> u32 {
        1
    }
    inner() + 1
}

pub fn may_panic(x: u32) -> u32 {
    if x > 1 {
        panic!("too big");
    }
    x
}

struct YieldOnce(bool);

impl Future for YieldOnce {
    type Output = ();
    fn poll(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<()> {
        if self.0 {
            Poll::Ready(())
        } else {
            self.0 = true;
            cx.waker().wake_by_ref();
            Poll::Pending
        }
    }
}

pub async fn step(tag: &str, yields: u32) -> String {
    for _ in 0..yields {
        YieldOnce(false).await;
    }
    leaf(tag)
}

pub fn leaf(tag: &str) -> String {
    tag.to_uppercase()
}

struct Noop;
impl Wake for Noop {
    fn wake(self: Arc<Self>) {}
}

/// Poll two futures in turn until both are done (a tiny join, as an executor would).
pub fn join_both<A: Future, B: Future>(a: A, b: B) -> (A::Output, B::Output) {
    let waker = Waker::from(Arc::new(Noop));
    let mut cx = Context::from_waker(&waker);
    let (mut a, mut b) = (Box::pin(a), Box::pin(b));
    let (mut ra, mut rb) = (None, None);
    while ra.is_none() || rb.is_none() {
        if ra.is_none() {
            if let Poll::Ready(v) = a.as_mut().poll(&mut cx) {
                ra = Some(v);
            }
        }
        if rb.is_none() {
            if let Poll::Ready(v) = b.as_mut().poll(&mut cx) {
                rb = Some(v);
            }
        }
    }
    (ra.unwrap(), rb.unwrap())
}
