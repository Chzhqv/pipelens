//! Plain keyword search over the FAQ list.

const FAQ: [(&str, &str); 3] = [
    ("how do refunds work", "Refunds reach your card within 5 working days."),
    ("where is my order", "Orders ship within 2 days; the status page shows where yours is."),
    ("how do i change my address", "Change your address under Account, then Addresses."),
];

/// Return the FAQ answers that share the most words with the question.
pub fn search(question: &str) -> Vec<&'static str> {
    let words: Vec<String> = question.to_lowercase().split_whitespace().map(String::from).collect();
    let mut scored: Vec<(usize, &'static str)> = FAQ
        .iter()
        .map(|(faq_question, answer)| (score(&words, faq_question), *answer))
        .filter(|(points, _)| *points > 0)
        .collect();
    scored.sort_by(|a, b| b.0.cmp(&a.0));
    scored.into_iter().take(2).map(|(_, answer)| answer).collect()
}

/// How many words of the question the FAQ entry shares.
fn score(words: &[String], faq_question: &str) -> usize {
    faq_question.split_whitespace().filter(|word| words.iter().any(|w| w == word)).count()
}
