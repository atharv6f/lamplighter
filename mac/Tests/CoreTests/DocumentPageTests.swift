// A document in the app: its page's text, with its lists, tables and charts.

import Foundation
import LinkRecords
import Testing

@testable import Core

/// A made-up plan, with one of everything a document has.
let planJSON = #"""
    [{"id":"p-000000000001","kind":"heading","name":"","settings":{"level":1},
    "body":{"runs":[{"text":"Lunch <club>"}]}},
    {"id":"p-000000000002","kind":"paragraph","name":"","settings":{},
    "body":{"runs":[{"text":"We eat on "},{"text":"Fridays","bold":true,"italic":true},
    {"text":" at "},{"text":"the park","link":"https://park.example/?a=1&b=2"},
    {"text":".\nBring "},{"text":"a cup","link":"javascript:alert(1)"}]}},
    {"id":"p-000000000003","kind":"note","name":"","settings":{},
    "body":{"runs":[{"text":"It may rain."}]}},
    {"id":"p-000000000004","kind":"heading","name":"","settings":{"level":2},
    "body":{"runs":[{"text":"Who brings what"}]}},
    {"id":"p-000000000005","kind":"item","name":"","settings":{"mark":"bullet","depth":0},
    "body":{"runs":[{"text":"Bread"}]}},
    {"id":"p-000000000006","kind":"item","name":"","settings":{"mark":"number","depth":1,"start":3},
    "body":{"runs":[{"text":"Rye"}]}},
    {"id":"p-000000000007","kind":"item","name":"","settings":{"mark":"number","depth":1},
    "body":{"runs":[{"text":"Oat"}]}},
    {"id":"p-000000000008","kind":"item","name":"","settings":{"mark":"box","depth":0},
    "body":{"done":true,"runs":[{"text":"Soup"}]}},
    {"id":"p-000000000009","kind":"table","name":"","settings":{"align":["","right"]},
    "body":{"columns":[[{"text":"Who"}],[{"text":"Cups"}]],
    "rows":[[[{"text":"Noor"}],[{"text":"3"}]],[[{"text":"Ivo","strike":true}],[]]]}},
    {"id":"p-00000000000a","kind":"chart","name":"","settings":{},
    "body":{"type":"line","title":"People at lunch","columns":["Week","People"],
    "rows":[["1",4],["2",7.5],["3",1200]]}},
    {"id":"p-00000000000b","kind":"code","name":"","settings":{},
    "body":{"text":"a < b","language":""}},
    {"id":"p-00000000000c","kind":"chart","name":"","settings":{},
    "body":{"broken":"type: pie"}},
    {"id":"p-00000000000d","kind":"hologram","name":"","settings":{},"body":{}}]
    """#

let planParts = try! JSONDecoder().decode([ArtifactPart].self, from: Data(planJSON.utf8))

@Test func aDocumentsPageHasEachOfItsParts() {
    let page = DocumentPage.text(of: planParts, look: sheetLook, version: 1)
    for words in [
        #"<h1 class="title" data-part="p-000000000001">Lunch &lt;club&gt;</h1>"#,
        "We eat on <strong><em>Fridays</em></strong> at ",
        #"<a href="https://park.example/?a=1&amp;b=2">the park</a>.<br>Bring a cup</p>"#,
        #"<p class="note" data-part="p-000000000003">It may rain.</p>"#,
        #"<th class="right" data-cell="0.1">Cups</th>"#,
        #"<td data-cell="2.0"><s>Ivo</s></td><td class="right" data-cell="2.1"></td>"#,
        "<figcaption>People at lunch</figcaption>", "<title>3: 1,200</title>",
        #"aria-label="People at lunch. 1: 4. 2: 7.5. 3: 1,200""#,
        "<code>a &lt; b</code>", "This chart can't be drawn", "<code>type: pie</code>",
    ] { #expect(page.contains(words), "\(words)") }
    #expect(!page.contains("javascript:"))
    #expect(!page.contains("<script"))
}

@Test func aPictureIsPrintedInOneBlockWithItsHeadings() {
    let (title, words, head, chart) = (planParts[0], planParts[2], planParts[3], planParts[9])
    func content(_ parts: [ArtifactPart]) -> String {
        DocumentPage.content(of: parts, look: sheetLook)
    }
    let page = DocumentPage.paper(
        of: [title, words, title, head, chart, chart, head, words], look: sheetLook, version: 1)
    let shown = [
        content([title, words]), "<section>", content([title, head, chart]), "</section><section>",
        content([chart]), "</section>", content([head, words]),
    ].joined().replacing(#" class="title""#, with: "")
    #expect(page.replacing(#" class="title""#, with: "").contains(">\(shown)</main>"))
}

@Test func aListsItemsStandUnderEachOther() {
    let list = Array(planParts[4...7])
    let bare = DocumentPage.content(of: list, look: sheetLook)
        .replacing(
            #/ (data-part|data-item|contenteditable|aria-[a-z]+|role|class)="[^"]*"/#, with: "")
    #expect(
        bare == "<ul><li><span>Bread</span><ol start=\"3\"><li><span>Rye</span></li>"
            + "<li><span>Oat</span></li></ol></li><li><button></button><span>Soup</span></li></ul>")
    #expect(
        DocumentPage.content(of: list, look: sheetLook).contains(
            #"aria-checked="true" aria-label="Soup""#))
}

@Test func aBulletListAfterANumberedOneIsAListOfItsOwn() {
    let items = [planParts[6], planParts[4]]
    let text = DocumentPage.content(of: items, look: sheetLook)
    #expect(text.contains("</li></ol><ul><li "))
}

@Test(arguments: [
    ([3.0, 9, 14], true, [0.0, 5, 10, 15]), ([0.1, 0.3], true, [0, 0.1, 0.2, 0.3]),
    ([980, 1010], false, [980, 990, 1000, 1010]), ([-4, 8], true, [-5, 0, 5, 10]),
    ([5, 5], false, [5, 5.25, 5.5, 5.75, 6]), ([0, 0], true, [0, 0.25, 0.5, 0.75, 1]),
])
func aChartsLinesStandAtRoundNumbers(values: [Double], fromZero: Bool, steps: [Double]) {
    let made = ChartScale(values, fromZero: fromZero).steps
    #expect(made.count == steps.count)
    #expect(zip(made, steps).allSatisfy { abs($0 - $1) < 1e-9 }, "\(made)")
}

@Test func aNumberIsWrittenAsItIsRead() {
    let written = [1_234_567.0, 0.5, -3, 0.00005, 100].map(DocumentChart.number)
    #expect(written == ["1,234,567", "0.5", "−3", "0.00005", "100"])
}
