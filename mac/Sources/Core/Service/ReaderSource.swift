// The reader: the service's own code run read-only while the service is not
// running, so the owner can read saved chats. The app makes its socket's
// folder for the owner alone, starts it, links to it as a source of its own,
// and ends it by closing its input when the service runs again.

import Foundation
import LinkRecords
import Observation
import Ports

/// Where the reader is, for "NotRunning" to draw.
public enum ReaderState: Sendable, Equatable {
    /// No reader runs.
    case off
    /// The reader was started and is not linked yet.
    case starting
    /// The reader is linked: its source holds the saved chats.
    case linked
    /// The reader did not start, or ended. The page says the saved history
    /// could not be read.
    case couldNotRead
}

/// Keeps the reader while the service is not running.
@MainActor @Observable public final class ReaderKeeper {
    /// Where the reader is.
    public private(set) var state = ReaderState.off
    /// The reader's source while one runs. Each start makes a new one, so
    /// nothing read before is kept.
    public private(set) var source: Source?
    private let steps: StepRunner
    private let files: any FileFacts
    private let ids: any IdSource
    private let clock: any Clock
    private let makeSource: @MainActor () -> Source
    private var step: LongStep?
    private var keeping: Task<Void, Never>?

    /// Makes the keeper. `makeSource` makes a reader's source, with the
    /// role `reader`, each time one starts.
    public init(
        steps: StepRunner, files: any FileFacts, ids: any IdSource, clock: any Clock,
        makeSource: @escaping @MainActor () -> Source
    ) {
        self.steps = steps
        self.files = files
        self.ids = ids
        self.clock = clock
        self.makeSource = makeSource
    }

    /// Starts the reader and links to it, unless one runs already.
    public func start() {
        guard state == .off || state == .couldNotRead else { return }
        state = .starting
        keeping = Task { await self.keep() }
    }

    /// Ends the reader by closing its standard input, then drops its source.
    public func stop() async {
        if state == .linked, let step {
            await endByClosingInput(step)
        } else {
            keeping?.cancel()
            await keeping?.value
        }
        keeping = nil
        await source?.client.close()
        step = nil
        source = nil
        state = .off
    }

    /// Closes the reader's input, which ends it, and waits for its end. A
    /// reader that has not ended after the grace time is stopped.
    private func endByClosingInput(_ step: LongStep) async {
        await step.closeInput()
        let clock = clock
        let grace = Task {
            if await clock.wait(seconds: Limits.killAfterSeconds) {
                await step.stop()
            }
        }
        await keeping?.value
        grace.cancel()
    }

    private func keep() async {
        guard let socket = readerSocket(files: files, ids: ids) else {
            state = .couldNotRead
            return
        }
        guard
            case .running(let running) = await steps.start(
                .readerStart, [.appPath(AppMadePath(socket))], from: .main)
        else {
            state = .couldNotRead
            return
        }
        step = running
        let source = makeSource()
        self.source = source
        guard await connectOnceOpen(source, to: socket, clock: clock) else {
            await running.stop()
            if !Task.isCancelled {
                state = .couldNotRead
            }
            return
        }
        state = .linked
        Task { await source.linked() }
        await waitForTheEnd(of: running)
    }

    /// The reader's lines are not read: it answers on its socket. Its end
    /// while it was linked means the saved history cannot be read any more.
    private func waitForTheEnd(of running: LongStep) async {
        while !Task.isCancelled {
            if case .ended = await running.next() {
                await source?.client.close()
                state = .couldNotRead
                return
            }
        }
    }
}

/// The name of the reader's socket in its folder.
private let socketName = "reader.sock"

/// The path of the reader's socket, in a folder made for the owner alone, with
/// any old socket there removed. Nil when no such folder can be had.
///
/// The folder is under Application Support. When that path would be longer
/// than macOS takes for a socket, it is a new folder with a random name in the
/// system's temporary folder for this user.
func readerSocket(files: any FileFacts, ids: any IdSource) -> String? {
    guard let home = files.homeFolder() else { return nil }
    var folder = home + "/Library/Application Support/Lamplighter-handtest"
    if (folder + "/" + socketName).utf8.count > Limits.socketPathBytes {
        let name = ids.newId()
        guard name.unicodeScalars.allSatisfy({ plainName.contains($0) }) else { return nil }
        folder = files.temporaryFolder() + "/lamplighter-" + name
    }
    guard files.makeOwnerOnlyFolder(at: folder) != .notMade, ownerAlone(folder, files: files)
    else { return nil }
    let socket = folder + "/" + socketName
    guard socket.utf8.count <= Limits.socketPathBytes,
        files.removeFile(at: socket) != .notRemoved
    else { return nil }
    return socket
}

/// Letters, digits and the dash: a name that cannot climb out of its folder.
private let plainName = CharacterSet(
    charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-")

/// Whether the path is a real folder, the owner's, that no one else may enter
/// or write to.
private func ownerAlone(_ folder: String, files: any FileFacts) -> Bool {
    guard let facts = files.facts(of: folder).first else { return false }
    return facts.kind == .folder && facts.ownerNumber == files.userNumber()
        && facts.permissions & 0o033 == 0 && !facts.accessListAllowsWriting
}
