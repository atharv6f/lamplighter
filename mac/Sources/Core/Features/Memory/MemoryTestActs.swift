// What the memory test's page does when the owner presses: run the test,
// which the service answers at once with the work it started, and stop the
// work while it runs. The page follows the work in the store, not the act.

import LinkRecords
import Observation

/// The memory test's presses.
@MainActor @Observable public final class MemoryTestActs {
    /// "Run it again".
    public let run: ActControl<MemoryTestParams, MemoryTestReturns>?
    /// "Stop".
    public let stop: ActControl<OperationCancelParams, OperationCancelReturns>?

    /// The presses, through the act runner of the source that drew the
    /// page. The reader has none.
    public init(acts: ActRunner?) {
        run = acts?.control(for: Calls.memoryTest)
        stop = acts?.control(for: Calls.operationCancel)
    }

    /// The owner pressed "Run it again". Nothing is sent while a test runs:
    /// the page draws the control off then, and this holds to it.
    public func runTest(_ page: MemoryTestState) async {
        guard page.running == nil else { return }
        await run?.press(MemoryTestParams())
    }

    /// The owner pressed "Stop" on the test running now.
    public func stopTest(_ running: MemoryTestRunning) async {
        await stop?.press(OperationCancelParams(operation: running.operation))
    }
}
