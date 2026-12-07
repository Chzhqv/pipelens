"""Write the reply to the customer."""

import anthropic

from support_bot import retrieve


def build_reply(question: str, context: str = "") -> str:
    """Answer a question using the FAQ and any extra context."""
    docs = retrieve.search(question)
    faq_text = "\n".join(doc["answer"] for doc in docs)
    client = anthropic.Anthropic()
    message = client.messages.create(
        model="claude-haiku-5-5",
        max_tokens=300,
        system="You are a friendly support agent. Use only the facts given.",
        messages=[{"role": "user", "content": f"{faq_text}\n{context}\n\n{question}"}],
    )
    return message.content[0].text
