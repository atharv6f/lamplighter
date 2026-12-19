// The check a reply's link passes before it may be offered to open: a plain
// web address, read the same by the owner and by a browser, and nothing
// else.

import Ports
import TestKit
import Testing

@testable import Core

@Test func aPlainWebAddressPassesWithItsHost() {
    #expect(
        checkedWebAddress("https://docs.example.invalid/library/dates.html#reading")
            == WebAddress(
                text: "https://docs.example.invalid/library/dates.html#reading",
                host: "docs.example.invalid"))
    #expect(checkedWebAddress("http://example.invalid:8080")?.host == "example.invalid")
    let atInPath = checkedWebAddress("https://example.invalid/@made-up?q=a&b=c")
    #expect(atInPath?.host == "example.invalid")
}

@Test func anyOtherSchemeFails() {
    for text in [
        "javascript:alert(1)", "file:///etc/hosts", "ftp://example.invalid/",
        "HTTPS://example.invalid", "//example.invalid/", "example.invalid",
        "data:text/html,made-up",
    ] {
        #expect(checkedWebAddress(text) == nil, "\(text)")
    }
}

@Test func aPlaceThatHidesAnotherHostFails() {
    for text in [
        "https://example.invalid@other.invalid/", "https://made-up:secret@example.invalid/",
        "https://example.invalid\\@other.invalid/", "https://example.invalid\\.other.invalid/",
        "https://exаmple.invalid/", "https://example.invalid\u{200B}/", "https://example .invalid/",
        "https://[::1]/", "https://.example.invalid/", "https://example.invalid-/",
        "https:///path", "https://example.invalid:0/", "https://example.invalid:65536/",
        "https://example.invalid:80:81/", "https://example.invalid:8a/",
    ] {
        #expect(checkedWebAddress(text) == nil, "\(text)")
    }
}

@Test func aBackslashFailsEvenInThePath() {
    // A browser reads it as a slash, so the address would not be the one
    // shown.
    #expect(checkedWebAddress("https://example.invalid/made\\up") == nil)
}

@Test func aLongAddressFails() {
    let path = String(repeating: "a", count: 2_000)
    #expect(checkedWebAddress("https://example.invalid/" + path) == nil)
}

@Test func theOpenerIsGivenOnlyAnAddressThatPassesAtThePress() async {
    let list = OpenList(settingsFile: "/made-up/lamplighter.toml")
    let pages = WebPageOpener(list)
    #expect(await pages.open("https://example.invalid/guide"))
    #expect(await !pages.open("javascript:made-up"))
    #expect(await !pages.open("https://example.invalid@other.invalid/"))
    #expect(await list.opened == ["https://example.invalid/guide"])
}
