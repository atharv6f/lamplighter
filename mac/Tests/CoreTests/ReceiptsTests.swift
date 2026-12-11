// The receipt: once for each out_id, again with the same request id after no
// answer while its row is seen, and after a refusal at most once a minute.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

/// Whether the rows are seen, as the tracker would say.
@MainActor private final class SeenRows {
    var seen = true
}

@MainActor private final class ReceiptRig {
    let acts = ActRig(capabilities: ["link", "sessions", "watch"])
    let rows = SeenRows()
    let receipts: Receipts

    init() {
        let rows = rows
        receipts = Receipts(runner: acts.runner, isSeen: { _ in rows.seen })
    }

    /// Says whether no line went out before a read the test makes, after a
    /// little time for one to go.
    func nothingSent(_ farEnd: PipeFarEnd) async -> Bool {
        try? await Task.sleep(for: .milliseconds(20))
        return await acts.link.nextIsOnlyARead(farEnd)
    }
}

private let outId = OutId(rawValue: "made-up-out")

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSeenRowSendsOneReceipt() async {
    let rig = ReceiptRig()
    let farEnd = await rig.acts.link.connect()
    rig.receipts.seen(outId)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("delivery.shown"))
    #expect(params(line)["out_id"] == .string("made-up-out"))
    #expect(params(line)["confirm"] == nil)
    await farEnd.write(resultLine(callNumber(line), DeliveryShownReturns(atPos: 2)))
    #expect(await rig.nothingSent(farEnd))
    rig.receipts.seen(outId)
    #expect(await rig.nothingSent(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReceiptIsSentOnceWhileItIsOnItsWay() async {
    let rig = ReceiptRig()
    let farEnd = await rig.acts.link.connect()
    rig.receipts.seen(outId)
    rig.receipts.seen(outId)
    let line = await sentCall(farEnd)
    #expect(await rig.nothingSent(farEnd))
    await farEnd.write(resultLine(callNumber(line), DeliveryShownReturns(atPos: 2)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func noAnswerSendsItAgainWithTheSameId() async {
    let rig = ReceiptRig()
    let farEnd = await rig.acts.link.connect()
    rig.receipts.seen(outId)
    let first = await sentCall(farEnd)
    rig.acts.sendSwitch.mayBeSent = false
    await farEnd.close()
    let back = await rig.acts.linkBack()
    let again = await sentCall(back)
    #expect(again["method"] == .string("delivery.shown"))
    #expect(requestId(again) == requestId(first))
    #expect(requestId(again) != nil)
    await back.write(resultLine(callNumber(again), DeliveryShownReturns(atPos: 2)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func noAnswerSendsNothingOnceTheRowIsNotSeen() async {
    let rig = ReceiptRig()
    let farEnd = await rig.acts.link.connect()
    rig.receipts.seen(outId)
    let first = await sentCall(farEnd)
    rig.acts.sendSwitch.mayBeSent = false
    rig.rows.seen = false
    await farEnd.close()
    let back = await rig.acts.linkBack()
    #expect(await rig.nothingSent(back))
    // Seen again, it goes with the same id.
    rig.rows.seen = true
    rig.receipts.seen(outId)
    let again = await sentCall(back)
    #expect(requestId(again) == requestId(first))
    await back.write(resultLine(callNumber(again), DeliveryShownReturns(atPos: 2)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReceiptWaitsUntilActsMayBeSent() async {
    let rig = ReceiptRig()
    let farEnd = await rig.acts.link.connect()
    rig.acts.sendSwitch.mayBeSent = false
    rig.receipts.seen(outId)
    #expect(await rig.nothingSent(farEnd))
    rig.acts.sendSwitch.mayBeSent = true
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("delivery.shown"))
    await farEnd.write(resultLine(callNumber(line), DeliveryShownReturns(atPos: 2)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedReceiptGoesAgainAtMostOnceAMinute() async {
    let rig = ReceiptRig()
    let farEnd = await rig.acts.link.connect()
    rig.receipts.seen(outId)
    let first = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(first), madeUpRefusal("not_found", kind: .invalidInput)))
    #expect(await rig.nothingSent(farEnd))
    #expect(
        rig.acts.log.events == [
            LogEvent(
                "act_not_taken",
                [LogField("call", .word("delivery.shown")), LogField("reason", .word("not_found"))])
        ])
    rig.receipts.seen(outId)
    #expect(await rig.nothingSent(farEnd))
    rig.acts.clock.advance(by: 59)
    rig.receipts.seen(outId)
    #expect(await rig.nothingSent(farEnd))
    rig.acts.clock.advance(by: 1)
    rig.receipts.seen(outId)
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("delivery.shown"))
    // A new request, since the service would give the first one's refusal.
    #expect(requestId(again) != requestId(first))
    await farEnd.write(resultLine(callNumber(again), DeliveryShownReturns(atPos: 2)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReceiptWaitsForALink() async {
    let rig = ReceiptRig()
    let farEnd = await rig.acts.link.connect()
    // The link is gone before the source's state says so.
    await farEnd.close()
    try? await Task.sleep(for: .milliseconds(20))
    rig.receipts.seen(outId)
    try? await Task.sleep(for: .milliseconds(20))
    let back = await rig.acts.link.connect()
    // The source's state moves on once it has linked again.
    rig.acts.sendSwitch.mayBeSent = false
    rig.acts.sendSwitch.mayBeSent = true
    let line = await sentCall(back)
    #expect(line["method"] == .string("delivery.shown"))
    await back.write(resultLine(callNumber(line), DeliveryShownReturns(atPos: 2)))
}
