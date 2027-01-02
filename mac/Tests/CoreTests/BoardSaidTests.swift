// What a whiteboard's page says you did, read with care: a page is not
// trusted to say it right.

import Testing

@testable import Core

@Suite struct BoardSaidTests {
    @Test(arguments: [
        (
            #"{"do":"place","at":{"box:b1":[1.04,2,146,60],"drawing:p-1":[5,-3]}}"#,
            BoardSaid.placed(
                [.box("b1"): BoardRect(left: 1, top: 2, right: 147, bottom: 62)],
                drawings: [.drawing("p-1"): BoardPoint(x: 5, y: -3)])
        ),
        (
            #"{"do":"add","shape":"oval","text":"Pack","place":[0,0,90,40],"from":"box:b1"}"#,
            .added(
                .init(
                    shape: .oval, text: "Pack",
                    place: BoardRect(left: 0, top: 0, right: 90, bottom: 40), from: .box("b1")))
        ),
        (#"{"do":"color","refs":["box:b1"],"color":"rose"}"#, .colored([.box("b1")], .rose)),
        (#"{"do":"join","from":"box:a","to":"box:b"}"#, .joined(.box("a"), .box("b"))),
        (
            #"{"do":"draw","points":[[0,0],[1.25,3]]}"#,
            .drew([BoardPoint(x: 0, y: 0), BoardPoint(x: 1.3, y: 3)])
        ),
        (#"{"do":"remove","refs":["arrow:a>b","song:x"]}"#, .removed([.arrow("a", "b")])),
        (#"{"do":"group","refs":["box:a"]}"#, .grouped([.box("a")])),
        (#"{"do":"ungroup","refs":["box:a"]}"#, .ungrouped([.box("a")])),
        (#"{"do":"copy","refs":["box:a"]}"#, .copied([.box("a")])),
        (#"{"do":"line","refs":["box:a"]}"#, .linedUp([.box("a")])),
        (#"{"do":"tidy"}"#, .tidied), (#"{"do":"undo"}"#, .undid), (#"{"do":"redo"}"#, .redid),
        (
            #"{"do":"typed","refs":["group:p-2"],"was":"One","text":"Two"}"#,
            .typed(TypedWords(ref: .group("p-2"), was: "One", text: "Two"))
        ),
        (
            #"{"do":"draft","draft":{"do":"typed","refs":["box:a"],"was":"","text":"Two"}}"#,
            .draft(.typed(TypedWords(ref: .box("a"), was: "", text: "Two")))
        ),
    ])
    func eachThingIsRead(_ text: String, _ said: BoardSaid) {
        #expect(BoardSaid(text) == said)
    }

    /// The page waits for an answer to what it said, so it is given one.
    @Test(arguments: [
        "{}", #"{"do":"dance"}"#, #"{"do":"place","at":{"box:b1":[1,2,146]}}"#,
        #"{"do":"place","at":{"box:b1":[1e9,2,146,60]}}"#,
        #"{"do":"place","at":{"box:b1":[1,2,146,5000]}}"#,
        #"{"do":"place","at":{"group:b1":[1,2,146,50]}}"#,
        #"{"do":"add","shape":"star","text":"Pack","place":[0,0,90,40]}"#,
        #"{"do":"add","shape":"text","text":"","place":[0,0,90,40]}"#,
        #"{"do":"color","refs":["box:b1"],"color":"url(x)"}"#, #"{"do":"join","from":"box:a"}"#,
        #"{"do":"draw","points":[[0,0]]}"#, #"{"do":"draw","points":[[0,0],[1]]}"#,
        #"{"do":"typed","refs":[],"was":"","text":""}"#,
    ])
    func whatIsNoDeedChangesNothing(_ text: String) {
        #expect(BoardSaid(text) == .calledOff)
    }

    @Test func whatIsNoJsonOfTheScriptIsNotHeard() {
        for text in ["x", #"{"do":7}"#, #"{"do":"draft"}"#, #"{"do":"draft","draft":{}}"#] {
            #expect(BoardSaid(text) == nil)
        }
    }

    @Test func aThingIsFoundByTheNameItWasGiven() {
        for ref in [
            BoardRef.box("a:b"), .arrow("a", "b"), .group("new:The move"), .drawing("new:1.0,2.0"),
        ] {
            #expect(BoardRef(ref.text) == ref)
        }
        #expect(BoardRef("arrow:a") == nil && BoardRef("box") == nil && BoardRef("x:y") == nil)
    }
}
