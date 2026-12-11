// The address check before the browser opens the trace viewer: an address
// that passes, and one for each part that can be wrong.

import Core
import Ports
import Testing

@Test func anAddressOnThisMacAtTheTracePortPasses() {
    let address = checkedTraceAddress(
        "http://127.0.0.1:6006/projects/made-up-run?view=spans&page=2", tracePort: 6006)
    #expect(address == TraceAddress(port: 6006, path: "/projects/made-up-run?view=spans&page=2"))
    #expect(address?.text == "http://127.0.0.1:6006/projects/made-up-run?view=spans&page=2")
    #expect(
        checkedTraceAddress("http://127.0.0.1:1/", tracePort: 1) == TraceAddress(port: 1, path: "/")
    )
    #expect(
        checkedTraceAddress("http://127.0.0.1:65535/a-b_c.d", tracePort: 65_535)
            == TraceAddress(port: 65_535, path: "/a-b_c.d"))
}

@Test(arguments: [
    "https://127.0.0.1:6006/",
    "HTTP://127.0.0.1:6006/",
    "file://127.0.0.1:6006/",
    "http:/127.0.0.1:6006/",
    " http://127.0.0.1:6006/",
])
func aSchemeOtherThanHttpFails(text: String) {
    #expect(checkedTraceAddress(text, tracePort: 6006) == nil)
}

@Test(arguments: [
    "http://localhost:6006/",
    "http://127.0.0.2:6006/",
    "http://127.0.0.1.example.invalid:6006/",
    "http://[::1]:6006/",
    "http://example.invalid:6006/",
])
func aHostOtherThanThisMacFails(text: String) {
    #expect(checkedTraceAddress(text, tracePort: 6006) == nil)
}

@Test(arguments: [
    "http://127.0.0.1/",
    "http://127.0.0.1:/",
    "http://127.0.0.1:0/",
    "http://127.0.0.1:65536/",
    "http://127.0.0.1:6007/",
    "http://127.0.0.1:+6006/",
    "http://127.0.0.1:6006a/",
    "http://127.0.0.1:0000006006/",
    "http://127.0.0.1:６００６/",
])
func aPortThatIsNotTheTracePortFails(text: String) {
    #expect(checkedTraceAddress(text, tracePort: 6006) == nil)
}

@Test func withNoTracePortOrOneOutOfRangeNothingPasses() {
    #expect(checkedTraceAddress("http://127.0.0.1:6006/", tracePort: nil) == nil)
    #expect(checkedTraceAddress("http://127.0.0.1:0/", tracePort: 0) == nil)
    #expect(checkedTraceAddress("http://127.0.0.1:65536/", tracePort: 65_536) == nil)
}

@Test func aUserNameFails() {
    #expect(checkedTraceAddress("http://owner@127.0.0.1:6006/", tracePort: 6006) == nil)
    #expect(checkedTraceAddress("http://owner:made-up@127.0.0.1:6006/", tracePort: 6006) == nil)
}

@Test func aFragmentFails() {
    #expect(checkedTraceAddress("http://127.0.0.1:6006/a#b", tracePort: 6006) == nil)
    #expect(checkedTraceAddress("http://127.0.0.1:6006/#", tracePort: 6006) == nil)
}

@Test(arguments: [
    "http://127.0.0.1:6006",
    "http://127.0.0.1:6006?a=b",
    "http://127.0.0.1:6006/a%2Fb",
    "http://127.0.0.1:6006/a b",
    "http://127.0.0.1:6006/a\nb",
    "http://127.0.0.1:6006/a\\b",
    "http://127.0.0.1:6006/@example.invalid",
    "http://127.0.0.1:6006/é",
    "http://127.0.0.1:6006/a;b",
])
func aPathThatIsNotPlainFails(text: String) {
    #expect(checkedTraceAddress(text, tracePort: 6006) == nil)
}
