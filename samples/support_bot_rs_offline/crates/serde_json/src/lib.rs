//! Stand-in for serde_json: a JSON value, `json!` (macro_rules, as in the real crate) and
//! a `DeserializeOwned` trait that only `Value` implements. Std only.

use std::collections::BTreeMap;
use std::fmt;
use std::ops::Index;

pub type Map = BTreeMap<String, Value>;

#[derive(Clone, Debug, Default, PartialEq)]
pub enum Value {
    #[default]
    Null,
    Bool(bool),
    Number(f64),
    String(String),
    Array(Vec<Value>),
    Object(Map),
}

static NULL: Value = Value::Null;

impl Value {
    pub fn as_str(&self) -> Option<&str> {
        match self {
            Value::String(s) => Some(s),
            _ => None,
        }
    }
    pub fn as_f64(&self) -> Option<f64> {
        match self {
            Value::Number(n) => Some(*n),
            _ => None,
        }
    }
    pub fn as_array(&self) -> Option<&Vec<Value>> {
        match self {
            Value::Array(a) => Some(a),
            _ => None,
        }
    }
    pub fn get(&self, key: &str) -> Option<&Value> {
        match self {
            Value::Object(m) => m.get(key),
            _ => None,
        }
    }
}

impl Index<&str> for Value {
    type Output = Value;
    fn index(&self, key: &str) -> &Value {
        self.get(key).unwrap_or(&NULL)
    }
}

impl Index<usize> for Value {
    type Output = Value;
    fn index(&self, i: usize) -> &Value {
        match self {
            Value::Array(a) => a.get(i).unwrap_or(&NULL),
            _ => &NULL,
        }
    }
}

macro_rules! from_number {
    ($($t:ty),*) => { $(impl From<$t> for Value { fn from(n: $t) -> Value { Value::Number(n as f64) } })* };
}
from_number!(i8, i16, i32, i64, isize, u8, u16, u32, u64, usize, f32, f64);

impl From<bool> for Value {
    fn from(b: bool) -> Value { Value::Bool(b) }
}
impl From<&str> for Value {
    fn from(s: &str) -> Value { Value::String(s.to_string()) }
}
impl From<&String> for Value {
    fn from(s: &String) -> Value { Value::String(s.clone()) }
}
impl From<String> for Value {
    fn from(s: String) -> Value { Value::String(s) }
}
impl From<Vec<Value>> for Value {
    fn from(v: Vec<Value>) -> Value { Value::Array(v) }
}
impl From<Map> for Value {
    fn from(m: Map) -> Value { Value::Object(m) }
}
impl<T: Into<Value>> From<Option<T>> for Value {
    fn from(o: Option<T>) -> Value { o.map(Into::into).unwrap_or(Value::Null) }
}

impl fmt::Display for Value {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Value::Null => f.write_str("null"),
            Value::Bool(b) => write!(f, "{b}"),
            Value::Number(n) => write!(f, "{n}"),
            Value::String(s) => write!(f, "{s:?}"),
            Value::Array(a) => {
                f.write_str("[")?;
                for (i, v) in a.iter().enumerate() {
                    if i > 0 { f.write_str(",")?; }
                    write!(f, "{v}")?;
                }
                f.write_str("]")
            }
            Value::Object(m) => {
                f.write_str("{")?;
                for (i, (k, v)) in m.iter().enumerate() {
                    if i > 0 { f.write_str(",")?; }
                    write!(f, "{k:?}:{v}")?;
                }
                f.write_str("}")
            }
        }
    }
}

#[derive(Debug)]
pub struct Error(pub String);
impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result { f.write_str(&self.0) }
}
impl std::error::Error for Error {}

/// What a stand-in client can turn a JSON answer into. Only `Value` here.
pub trait DeserializeOwned: Sized {
    fn from_value(value: Value) -> Result<Self, Error>;
}
impl DeserializeOwned for Value {
    fn from_value(value: Value) -> Result<Self, Error> { Ok(value) }
}

pub fn to_string(value: &Value) -> Result<String, Error> {
    Ok(value.to_string())
}

/// `json!`: objects with literal keys, arrays and any expression that converts into `Value`.
#[macro_export]
macro_rules! json {
    (@obj $m:ident ()) => {};
    (@obj $m:ident ($k:literal : $($v:tt)+)) => { $m.insert(::std::string::String::from($k), $crate::json!($($v)+)); };
    (@obj $m:ident ($($cur:tt)*) , $($rest:tt)*) => { $crate::json!(@obj $m ($($cur)*)); $crate::json!(@obj $m () $($rest)*); };
    (@obj $m:ident ($($cur:tt)*) $next:tt $($rest:tt)*) => { $crate::json!(@obj $m ($($cur)* $next) $($rest)*); };
    (@arr $v:ident ()) => {};
    (@arr $v:ident ($($cur:tt)+)) => { $v.push($crate::json!($($cur)+)); };
    (@arr $v:ident ($($cur:tt)*) , $($rest:tt)*) => { $crate::json!(@arr $v ($($cur)*)); $crate::json!(@arr $v () $($rest)*); };
    (@arr $v:ident ($($cur:tt)*) $next:tt $($rest:tt)*) => { $crate::json!(@arr $v ($($cur)* $next) $($rest)*); };
    (null) => { $crate::Value::Null };
    ({ $($body:tt)* }) => {{
        #[allow(unused_mut)]
        let mut map = $crate::Map::new();
        $crate::json!(@obj map () $($body)*);
        $crate::Value::Object(map)
    }};
    ([ $($body:tt)* ]) => {{
        #[allow(unused_mut)]
        let mut items: ::std::vec::Vec<$crate::Value> = ::std::vec::Vec::new();
        $crate::json!(@arr items () $($body)*);
        $crate::Value::Array(items)
    }};
    ($e:expr) => { $crate::Value::from($e) };
}
