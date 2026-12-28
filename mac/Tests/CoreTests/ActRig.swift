// An act runner on a link client over a pipe, with a service the test plays
// and a switch for whether acts may be sent.

import Core
import Foundation
import LinkRecords
import Observation
import TestKit

/// Whether acts may be sent, as the source's state would say. Observed, as
/// the watcher's state is.
@MainActor @Observable final class SendSwitch {
    var mayBeSent = true
}

@MainActor final class ActRig {
    let link: LoaderRig
    /// The runner's own clock, so its waits are counted apart from the
    /// client's.
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let log = LogList()
    let sendSwitch = SendSwitch()
    let presence: ScriptedPresence
    let keys: KeysInMemory
    let runner: ActRunner

    init(
        capabilities: [String] = ["link", "sessions", "run_record"],
        presence: ScriptedPresence = ScriptedPresence(), keys: KeysInMemory = KeysInMemory(),
        finger: ScriptedFinger? = nil
    ) {
        link = LoaderRig(capabilities: capabilities)
        let sendSwitch = sendSwitch
        self.presence = presence
        self.keys = keys
        runner = ActRunner(
            client: link.client, ids: CountingIds(), clock: clock, log: log, presence: presence,
            signer: keys, finger: finger.map { [clock] in FingerTurn(finger: $0, clock: clock) },
            maySend: { _ in sendSwitch.mayBeSent })
    }

    /// A control for renaming a chat.
    func rename() -> ActControl<SessionRenameParams, SessionRenameReturns> {
        runner.control(for: Calls.sessionRename)
    }

    /// Waits until the runner is waiting on its clock.
    func runnerWaits() async {
        // A time limit cancels the test, and a loop that never asks would
        // hold it for ever.
        while clock.waitCount == 0, !Task.isCancelled {
            await Task.yield()
        }
    }
}

let renameParams = SessionRenameParams(
    session: SessionId(rawValue: "made-up-session"), name: "Trip")

let renamed = SessionRenameReturns(atPos: 4)

/// The request id an act's line carries.
func requestId(_ line: [String: Json]) -> Json? {
    guard case .object(let params) = line["params"] else { return nil }
    return params["request_id"]
}

/// A refusal's line, with every field of the refusal as given.
func refusalLine(_ id: Int, _ refused: ErrorData) -> [UInt8] {
    Array(
        #"{"jsonrpc":"2.0","id":\#(id),"error":{"code":-32000,"message":"m","data":\#(encodedJSON(refused))}}"#
            .utf8) + [10]
}

func madeUpRefusal(
    _ reason: String, kind: FailureKind, effect: FailureEffect = .none,
    challenge: Challenge? = nil
) -> ErrorData {
    ErrorData(
        kind: kind, effect: effect, reason: reason,
        message: MarkedText(text: "made-up words", source: .harness, unseen: [], cut: false),
        challenge: challenge)
}

/// A challenge that runs out a minute after the rig's clocks start.
func madeUpChallenge(_ level: ConfirmLevel) -> Challenge {
    Challenge(
        id: ChallengeId(rawValue: "made-up-challenge"), level: level,
        statement: [MarkedText(text: "Rename the chat", source: .harness, unseen: [], cut: false)],
        accepts: [], expiresAt: Time(Date(timeIntervalSince1970: 1_796_854_564)))
}
