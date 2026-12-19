// The code highlighter's HTML read into runs of the app's kinds of code.
// The HTML here is what highlight.js 11.11.1 gives for the made-up lines.

import Testing

@testable import Core

@Test func eachSpanGivesItsCharactersItsKind() throws {
    // def f(x: int):  # it's
    let html =
        #"<span class="hljs-keyword">def</span> <span class="hljs-title function_">f</span>(<span class="hljs-params">x: <span class="hljs-built_in">int</span></span>):  <span class="hljs-comment"># it&#x27;s &lt;a&gt; &amp; &quot;b&quot;</span>"#
    #expect(
        codeRuns(ofHighlighted: html) == [
            CodeRun("def", .keyword), CodeRun(" ", nil), CodeRun("f", .title), CodeRun("(", nil),
            CodeRun("x: ", nil), CodeRun("int", .type), CodeRun("):  ", nil),
            CodeRun(#"# it's <a> & "b""#, .comment),
        ])
}

@Test func aSpanOfNoKindTakesTheKindAroundIt() throws {
    // echo "$HOME"
    let html =
        #"<span class="hljs-built_in">echo</span> <span class="hljs-string">&quot;<span class="hljs-variable">$HOME</span>&quot;</span>"#
    #expect(
        codeRuns(ofHighlighted: html) == [
            CodeRun("echo", .type), CodeRun(" ", nil), CodeRun("\"", .string),
            CodeRun("$HOME", .string), CodeRun("\"", .string),
        ])
}

@Test func anythingButSpansAndEscapesLeavesTheBlockPlain() {
    #expect(codeRuns(ofHighlighted: #"<b>bold</b>"#) == nil)
    #expect(codeRuns(ofHighlighted: #"<span class="hljs-keyword">open"#) == nil)
    #expect(codeRuns(ofHighlighted: #"a</span>"#) == nil)
    #expect(codeRuns(ofHighlighted: "a &nbsp; b") == nil)
    #expect(codeRuns(ofHighlighted: #"<span class="hljs-keyword"#) == nil)
}

@Test func onlyALanguageWithACarriedGrammarIsColoured() {
    #expect(codeGrammar(of: "Python") == "python")
    #expect(codeGrammar(of: "Shell") == "bash")
    #expect(codeGrammar(of: "TOML") == "ini")
    #expect(codeGrammar(of: "Text") == nil)
    #expect(codeGrammar(of: "elixir") == nil)
}
