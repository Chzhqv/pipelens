use edge_rs::*;

fn main() {
    let a = A;
    println!("{}", a.greet());
    println!("{} {}", biggest(&[1, 5, 3]), biggest(&[1.0, 0.5]));
    const NINE: u32 = square(3);
    println!("{} {}", NINE, square(4));
    println!("{} {}", seven(), outer());
    std::panic::set_hook(Box::new(|_| {}));
    let caught = std::panic::catch_unwind(|| may_panic(5));
    println!("caught: {}", caught.is_err());
    let add = |x: u32| x + 1;
    println!("{}", add(1));
    println!("{}", std::thread::spawn(|| leaf("t")).join().unwrap());
    println!("{:?}", join_both(step("x", 2), step("y", 1)));
}
