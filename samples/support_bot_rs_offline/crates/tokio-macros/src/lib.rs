//! Stand-in for tokio-macros: `#[tokio::main]` with the toolchain's own `proc_macro` only
//! (no syn, no quote). `async fn main() BODY` becomes `fn main() { ::tokio::runtime::block_on(async BODY) }`;
//! the body's tokens keep their spans, so its line numbers do not change.

use proc_macro::{Delimiter, Group, Ident, Punct, Spacing, Span, TokenStream, TokenTree};

#[proc_macro_attribute]
pub fn main(_args: TokenStream, item: TokenStream) -> TokenStream {
    let mut tokens: Vec<TokenTree> = item.into_iter().collect();
    let body = match tokens.pop() {
        Some(TokenTree::Group(g)) if g.delimiter() == Delimiter::Brace => g,
        _ => panic!("#[tokio::main] stand-in: expected a function with a body"),
    };
    let mut out: Vec<TokenTree> = Vec::new();
    let mut dropped_async = false;
    for token in tokens {
        if !dropped_async {
            if let TokenTree::Ident(ident) = &token {
                if ident.to_string() == "async" {
                    dropped_async = true;
                    continue;
                }
            }
        }
        out.push(token);
    }
    let mut call: Vec<TokenTree> = Vec::new();
    for name in ["tokio", "runtime", "block_on"] {
        call.push(TokenTree::Punct(Punct::new(':', Spacing::Joint)));
        call.push(TokenTree::Punct(Punct::new(':', Spacing::Alone)));
        call.push(TokenTree::Ident(Ident::new(name, Span::call_site())));
    }
    let future: TokenStream = [TokenTree::Ident(Ident::new("async", Span::call_site())), TokenTree::Group(body.clone())].into_iter().collect();
    call.push(TokenTree::Group(Group::new(Delimiter::Parenthesis, future)));
    let mut new_body = Group::new(Delimiter::Brace, call.into_iter().collect());
    new_body.set_span(body.span());
    out.push(TokenTree::Group(new_body));
    out.into_iter().collect()
}
