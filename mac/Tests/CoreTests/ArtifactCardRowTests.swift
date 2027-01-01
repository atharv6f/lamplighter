// Where the card of an artifact stands in a chat: under each run that made or
// changed it, also while that run goes on or waits for the owner.

import Core
import LinkRecords
import Testing

private let made = "a-00000000000a"

private func madeStep(_ id: String, artifact: String?, run: String = "r1") -> String {
    stepJSON(id, step: 1, label: "made_page", run: run, artifact: artifact)
}

@MainActor @Test func eachRunHasOneCardForWhatItMadeOrChanged() throws {
    let store = try chatStore(
        session: sessionJSON(run: "r2"),
        items: [
            messageJSON("m1", "Compare renting and buying"),
            madeStep("t1", artifact: nil), madeStep("t2", artifact: made),
            stepJSON("t3", step: 2, label: "changed_page", artifact: made),
            replyJSON("y1"),
            messageJSON("m2", "Make it shorter", run: "r2"),
            stepJSON("t4", step: 1, label: "changed_page", run: "r2", artifact: made),
            madeStep("t5", artifact: "a-00000000000b", run: "r2"),
            replyJSON("y2", run: "r2"),
        ],
        runs: [runJSON(fields: endedDone), runJSON("r2", fields: endedDone)])
    let rows = shownRows(store)
    #expect(
        rows.map(\.id) == [
            "message:m1", "work:t1", "reply:y1", "artifact:" + made, "run:r1",
            "message:m2", "work:t4", "reply:y2", "artifact:" + made + ":r2",
            "artifact:a-00000000000b", "run:r2",
        ])
    #expect(rows[3].tie(to: rows[2]) == .sameAnswer)
    #expect(rows[4].tie(to: rows[3]) == .sameAnswer)
}

@MainActor @Test func onlyTheRunThatMadeAnArtifactShowsItsPicture() throws {
    let store = try chatStore(
        session: sessionJSON(run: "r2"),
        items: [
            madeStep("t1", artifact: made),
            stepJSON("t2", step: 2, label: "changed_page", artifact: made),
            stepJSON("t3", step: 1, label: "changed_page", run: "r2", artifact: made),
        ],
        runs: [runJSON(fields: endedDone), runJSON("r2", fields: endedDone)])
    let changedBy = shownRows(store).flatMap { row -> [ArtifactChange?] in
        if case .artifact(let found) = row { [found.changedBy] } else { [] }
    }
    #expect(changedBy == [nil, .run(RunId(rawValue: "r2"))])
}

@Test func aChangedArtifactsCardSaysWhatChanged() {
    #expect(ArtifactWords.changed(.sheet) == "Changed a sheet")
    #expect(ArtifactWords.changed(.slides) == "Changed slides")
    #expect(ArtifactWords.changed(ArtifactType(rawValue: "made_up")) == "Changed")
}

@MainActor @Test func aCardKnowsTheTitleItsArtifactWasMadeWith() throws {
    let store = try chatStore(
        session: sessionJSON(),
        items: [
            stepJSON("t1", step: 1, label: "made_page", asked: "Rent or buy", artifact: made),
            stepJSON("t2", step: 2, label: "changed_page", artifact: "a-00000000000b"),
        ],
        runs: [runJSON(fields: endedDone)])
    let titles = shownRows(store).flatMap { row -> [String?] in
        if case .artifact(let found) = row { [found.madeAs?.text] } else { [] }
    }
    #expect(titles == ["Rent or buy", nil])
}

@MainActor @Test func theCardIsThereWhileItsRunGoesOn() throws {
    let store = try chatStore(
        session: sessionJSON(state: "working"),
        items: [messageJSON("m1", "Compare renting and buying"), madeStep("t1", artifact: made)],
        runs: [
            runJSON(
                fields: #""state": "working", "differs": false, "changes": 0, "can_undo": false"#)
        ])
    #expect(
        shownRows(store).map(\.id)
            == ["message:m1", "work:t1", "artifact:" + made, "working:r1"])
}

@MainActor @Test func theCardIsThereWhileItsRunWaitsForTheOwner() throws {
    let store = try chatStore(
        session: sessionJSON(state: "asking"),
        items: [messageJSON("m1", "Compare renting and buying"), madeStep("t1", artifact: made)],
        runs: [
            runJSON(
                fields: #""state": "asking", "differs": false, "changes": 0, "can_undo": false"#)
        ])
    #expect(shownRows(store).map(\.id) == ["message:m1", "work:t1", "artifact:" + made])
}

@Test func everyTypeOfArtifactHasItsWord() {
    #expect(ArtifactType.known.allSatisfy { ArtifactWords.type($0) != nil })
    #expect(ArtifactWords.type(ArtifactType(rawValue: "made_up")) == nil)
}
