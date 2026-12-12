// A step that runs long: an update, a sign-in, a model's download, the
// reader. It gives one JSON object on each line as it goes, read as data,
// and the app can stop it or close its input.

import LinkRecords
import Ports

/// What came of starting a step that runs long.
public enum LongStepStart {
    /// It runs.
    case running(LongStep)
    /// Nothing ran.
    case notRun(StepRefusal)
}

/// One thing a step that runs long gave.
public enum LongStepEvent: Sendable, Equatable {
    /// One line that is one JSON object, with its fields.
    case line([String: Json])
    /// A line that is not one JSON object, or longer than the cap.
    case badLine
    /// The program ended: by itself, at the step's time limit, or because the
    /// app stopped it. Only this comes from then on.
    case ended(RunEnding)
}

/// A step that runs long, while it runs.
@MainActor public final class LongStep {
    private let step: Step
    private let run: any LongRun
    private let log: any EventLog
    private var ending: RunEnding?

    init(_ step: Step, run: any LongRun, log: any EventLog) {
        self.step = step
        self.run = run
        self.log = log
    }

    /// Gives the next line or the end, waiting for it. Only one call waits at
    /// a time.
    public func next() async -> LongStepEvent {
        if let ending {
            return .ended(ending)
        }
        switch await run.next() {
        case .line(let bytes):
            guard let object = oneObject(bytes) else { return .badLine }
            return .line(object)
        case .lineCut:
            return .badLine
        case .ended(let how, let errorBytes):
            ending = how
            logEnding(of: step, how, errorBytes: errorBytes, in: log)
            return .ended(how)
        }
    }

    /// Reads to the end and gives what the step's last result line says:
    /// the line with `ok` that came last, read as a short step's result is.
    /// Each line between, its progress, goes to `progress` as it comes.
    public func untilEnded(
        progress: @MainActor ([String: Json]) -> Void = { _ in }
    ) async -> StepOutcome {
        var result: [String: Json]?
        while true {
            switch await next() {
            case .line(let object) where object["ok"] != nil: result = object
            case .line(let object): progress(object)
            case .badLine: continue
            case .ended(.tookTooLong):
                return .failed(
                    StepFailure(reason: StepReason.tookTooLong, message: nil, ending: .tookTooLong))
            case .ended(let ending):
                guard let result else {
                    return .failed(
                        StepFailure(reason: StepReason.badOutput, message: nil, ending: ending))
                }
                return outcome(ofResult: result, ending: ending)
            }
        }
    }

    /// Ends the program and every program it started: the owner's "Stop" or
    /// "Stop waiting".
    public func stop() async {
        await run.stop()
    }

    /// Closes the program's standard input, which ends the reader.
    public func closeInput() async {
        await run.closeInput()
    }
}
