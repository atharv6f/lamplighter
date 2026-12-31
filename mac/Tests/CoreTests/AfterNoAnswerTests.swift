// The presses under a run that got no answer: another model is asked only once
// the chat has it, and a paid one only with the owner's yes.

import LinkRecords
import TestKit
import Testing

@testable import Core

@MainActor private final class NoAnswerRig {
    let acts = ActRig(capabilities: ["link", "models", "sessions", "chat_model"])
    lazy var model = ChatModel(
        session: SessionId(rawValue: "s1"), acts: acts.runner, loader: acts.link.loader,
        paid: { _ in nil })
    lazy var after = AfterNoAnswer(acts: acts.runner, model: model)
}

private let isSet = SessionSetModelReturns(session: MadeUp.session("s1"), atPos: 5)
private let run = RunId(rawValue: "r1")
private let paid = PaidModel(model: RecordText("Made-Up Paid 2"), account: .words("Anthropic"))

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [true, false])
func anotherModelIsAskedOnceTheChatHasIt(isSentOut: Bool) async {
    let rig = NoAnswerRig()
    let farEnd = await rig.acts.link.connect()
    let other = OtherModel(
        model: paid.model, own: "paid", sentTo: isSentOut ? paid : nil)
    async let pressed: Void = rig.after.use(other, for: run)
    let set = await sentCall(farEnd)
    #expect(set["method"] == .string("session.set_model"))
    #expect(params(set)["model"] == .string("paid"))
    #expect((params(set)["send_out"] ?? .null) == (isSentOut ? .bool(true) : .null))
    await farEnd.write(resultLine(callNumber(set), isSet))
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("run.again"))
    #expect(params(again)["run"] == .string("r1"))
    await farEnd.write(
        resultLine(
            callNumber(again), RunAgainReturns(session: SessionId(rawValue: "s1"), atPos: 6)))
    await pressed
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatThatKeptItsModelIsNotAskedAgain() async {
    let rig = NoAnswerRig()
    let farEnd = await rig.acts.link.connect()
    let main = OtherModel(model: paid.model, own: nil, sentTo: nil)
    async let pressed: Void = rig.after.use(main, for: run)
    let set = await sentCall(farEnd)
    #expect((params(set)["model"] ?? .null) == .null)
    await farEnd.write(refusalLine(callNumber(set), madeUpRefusal("run_open", kind: .conflict)))
    await pressed
    #expect(rig.after.again?.state == .ready)
}
