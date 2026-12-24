"""Adapters for outside services. Each module has a small interface, a mock that
works with no accounts or keys, and a registry that picks one from the environment.

    llm       chat with tool use (mock | anthropic | openai)
    tryon     hosted virtual try-on API (or "not_configured")
    push      web push notifications
    calendar  Google / Outlook calendar connect and events
    payments  checkout, billing portal, webhooks and one-off charges
    affiliate shopping catalog with tracked links
    resale    publishing listings to eBay, Vinted and Depop
"""
