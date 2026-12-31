// The shapes that keep a text out of a notification. Every secret here is made
// up, and those that look like a maker's are put together from parts, so no
// scan of the repository takes one for real.

import Testing

@testable import Core

private let letters = "abcdefghijklmnopqrstuvwxyz0123456789"

private let secrets: [String] = [
    "-----BEGIN MADE-UP PRIVATE KEY-----",
    "use sk-ant" + "-" + letters,
    "gh" + "p_" + letters,
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "xoxb" + "-made-up-made-up",
    "sk_live" + "_" + letters,
    "eyJ" + letters + ".eyJ" + letters,
    "Password: made-up",
    "the PIN is 4821",
    "curl -H x?token=made-up",
    "aB3dE5gH7jK9mN1pQ2rS4tU6vW8xY0zC",
    "card 4111 1111 1111 1111 12/30",
]

private let plain: [String] = [
    "",
    "Save this file? /Users/made-up/Documents/lamplighter/notes/lisbon-hotels.md",
    "Reset my password",
    "3 invoices filed, 2 wait for you",
    "Call 415 555 0100 about order 4111 1111 1111 1112",
    "https://example.invalid/articles/how-to-plan-a-trip",
]

@Test(arguments: secrets) func aSecretsShapeIsFound(text: String) {
    #expect(looksLikeASecret(text))
}

@Test(arguments: plain) func plainWordsAreNot(text: String) {
    #expect(!looksLikeASecret(text))
}
