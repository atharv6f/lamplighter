// What came of pressing a step, and how a short step's output is read: as
// data, one JSON object, and nothing a program prints is taken as the app's
// own words.

import Foundation
import LinkRecords
import Ports

/// What came of a step.
public enum StepOutcome: Sendable, Equatable {
    /// It ran and its result says `ok`. The fields are the result's others.
    case done([String: Json])
    /// It ran and failed.
    case failed(StepFailure)
    /// Nothing ran.
    case notRun(StepRefusal)
}

/// A step that ran and failed.
public struct StepFailure: Sendable, Equatable {
    /// The result's reason, or one of this app's own in `StepReason`.
    public let reason: String
    /// The result's message, a text the app did not write. Nil when there was
    /// none.
    public let message: String?
    /// How the program ended, so a failure with no message can be told in the
    /// app's own words for its exit code.
    public let ending: RunEnding
}

/// The reasons a step fails with that are this app's own, not a command's.
public enum StepReason {
    /// The output was more than the cap, or not one JSON object with `ok`.
    public static let badOutput = "bad_output"
    /// The time limit came first.
    public static let tookTooLong = "took_too_long"
    /// A program that gives no result object of its own, as `launchctl`,
    /// ended with anything but success.
    public static let programFailed = "program_failed"
    /// The owner turned off the service inside the app in System Settings.
    public static let turnedOff = "turned_off"
    /// macOS did not start the service inside the app.
    public static let macDidNotStart = "mac_did_not_start"
    /// macOS did not stop it.
    public static let macDidNotStop = "mac_did_not_stop"
    /// This Mac could not check that the owner is the one who presses.
    public static let cannotCheckOwner = "cannot_check_owner"
    /// The app could not move itself to the Trash.
    public static let notInTrash = "not_in_trash"
}

/// Why nothing ran.
public enum StepRefusal: Sendable, Equatable {
    /// The control was drawn from a source that may not run this step, or
    /// the watcher's state does not allow it now. A fault of the app's own.
    case notFromThisSource
    /// The step was pressed in the other form: one that runs long as one
    /// that ends with one result, or the other way round. A fault of the
    /// app's own.
    case otherForm
    /// A secret was given to a step that takes none, or none to the one that
    /// takes one. A fault of the app's own.
    case secretDoesNotFit
    /// An argument does not fit its kind, or there are too few or too many.
    /// The control says "This name cannot be passed to a command".
    case argumentDoesNotFit
    /// The owner's home folder could not be read from the user's record.
    case noHomeFolder
    /// The command failed the check before every run.
    case unsafeCommand(PathProblem)
    /// The program could not be started.
    case couldNotStart
}

/// What a short run's output says.
func outcome(of run: ShortRun) -> StepOutcome {
    switch run.ending {
    case .couldNotStart:
        return .notRun(.couldNotStart)
    case .tookTooLong:
        return .failed(
            StepFailure(reason: StepReason.tookTooLong, message: nil, ending: .tookTooLong))
    // A short run has no stop, so `.stopped` does not come. It would be read
    // like any other ending.
    case .exited, .signalled, .stopped:
        guard !run.outputCut, let result = oneObject(run.output) else {
            return badOutput(run.ending)
        }
        return outcome(ofResult: result, ending: run.ending)
    }
}

/// What one result object says. `ok` is only taken from a program that
/// exited with 0, and a failure must give its reason.
func outcome(ofResult result: [String: Json], ending: RunEnding) -> StepOutcome {
    switch (result["ok"], result["reason"], result["message"]) {
    case (.bool(true), _, _) where ending == .exited(code: 0):
        return .done(result.filter { $0.key != "ok" })
    case (.bool(false), .string(let reason), nil), (.bool(false), .string(let reason), .null):
        return .failed(StepFailure(reason: reason, message: nil, ending: ending))
    case (.bool(false), .string(let reason), .string(let message)):
        return .failed(StepFailure(reason: reason, message: message, ending: ending))
    default:
        return badOutput(ending)
    }
}

/// What `launchctl` says, which writes no result object: done when it
/// exits with 0, and failed with how it ended otherwise.
func outcome(ofLaunchctl run: ShortRun) -> StepOutcome {
    switch run.ending {
    case .couldNotStart: .notRun(.couldNotStart)
    case .exited(code: 0): .done([:])
    case .tookTooLong:
        .failed(StepFailure(reason: StepReason.tookTooLong, message: nil, ending: .tookTooLong))
    case .exited, .signalled, .stopped:
        .failed(StepFailure(reason: StepReason.programFailed, message: nil, ending: run.ending))
    }
}

private func badOutput(_ ending: RunEnding) -> StepOutcome {
    .failed(StepFailure(reason: StepReason.badOutput, message: nil, ending: ending))
}

/// The output read as one JSON object, or nil when it is anything else.
func oneObject(_ output: [UInt8]) -> [String: Json]? {
    guard case .object(let object) = try? JSONDecoder().decode(Json.self, from: Data(output))
    else { return nil }
    return object
}
