// The walls round an artifact's page that are plain text: the policy in
// front of it, and which addresses it may open.

import Testing

@testable import Core

@Test func thePolicyComesBeforeAnythingThePageWrote() {
    let text = WalledText.page("<!doctype html><head><title>Rent or buy</title>")
    #expect(
        text == """
            <!doctype html><meta charset="utf-8">\
            <meta http-equiv="Content-Security-Policy" content="default-src 'none'; \
            script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; \
            font-src data:; form-action 'none'; base-uri 'none'">\
            <!doctype html><head><title>Rent or buy</title>
            """)
}

@Test(arguments: [
    // The page itself: its first load, then only a jump inside it.
    ("about:blank", true, true, true),
    ("about:blank", true, false, false),
    ("about:blank#rent", true, false, true),
    ("about:srcdoc", true, false, false),
    // A frame in it.
    ("about:blank", false, false, true),
    ("about:srcdoc", false, false, true),
    ("about:srcdoc#rent", false, false, true),
    ("data:text/html,x", false, false, false),
    ("blob:null/1", false, false, false),
    ("", false, false, false),
    // Addresses, and other apps.
    ("https://example.com/#about:blank", true, true, false),
    ("https://example.com", false, false, false),
    ("about:blankets", true, true, false),
    ("mailto:someone@example.com", true, false, false),
    ("lamplighter://chat/made-up", true, false, false),
    ("file:///etc/hosts", true, true, false),
]) func aPageOpensOnlyItself(
    address: String, inPageItself: Bool, isItsFirstLoad: Bool, allowed: Bool
) {
    #expect(
        WalledMoves.allows(
            address, inPageItself: inPageItself, isItsFirstLoad: isItsFirstLoad, isReload: false)
            == allowed)
}

@Test func aPageDoesNotLoadItselfAgainAfterAJump() {
    #expect(
        !WalledMoves.allows(
            "about:blank#rent", inPageItself: true, isItsFirstLoad: false, isReload: true))
}
