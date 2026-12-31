// Option-Space from any app, through the Mac's own table of hot keys. Only
// that table gives an app one key without the permission to watch every key
// the owner types. It is Carbon's: no newer framework has a call for it.

import Carbon.HIToolbox
import Ports

/// The Mac's hot key for Option-Space.
@MainActor public final class OptionSpaceKey: AnywhereKey {
    private nonisolated let presses = PressSlot()
    private var key: EventHotKeyRef?
    private var handler: EventHandlerRef?

    /// The key, not listened for yet.
    public init() {}

    /// Takes the key, or gives it back.
    public func listen(_ on: Bool) async {
        if on {
            take()
        } else if let taken = key {
            UnregisterEventHotKey(taken)
            key = nil
        }
    }

    /// The next press.
    public nonisolated func nextPress() async -> Bool {
        await presses.next()
    }

    private func take() {
        guard key == nil else { return }
        hearPresses()
        // The four letters tell this app's hot keys apart. It has one.
        let name = EventHotKeyID(signature: 0x4C41_4D50, id: 1)
        var taken: EventHotKeyRef?
        let said = RegisterEventHotKey(
            UInt32(kVK_Space), UInt32(optionKey), name, GetApplicationEventTarget(), 0, &taken)
        if said == noErr {
            key = taken
        }
    }

    /// Hears the app's hot keys. The handler stays for the app's whole run,
    /// and holds only the slot the presses go in.
    private func hearPresses() {
        guard handler == nil else { return }
        var kind = EventTypeSpec(
            eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(
            GetApplicationEventTarget(),
            { _, _, slot in
                guard let slot else { return OSStatus(eventNotHandledErr) }
                let presses = Unmanaged<PressSlot>.fromOpaque(slot).takeUnretainedValue()
                Task { await presses.pressed() }
                return noErr
            }, 1, &kind, Unmanaged.passRetained(presses).toOpaque(), &handler)
    }
}

/// A press not yet given, and the caller waiting for the next. A caller that
/// stops waiting gets false. A new caller takes the place of one still
/// waiting, which gets false.
actor PressSlot {
    private var isPressed = false
    private var waiting: (number: Int, continuation: CheckedContinuation<Bool, Never>)?
    private var callers = 0

    func pressed() {
        if let waiting {
            self.waiting = nil
            waiting.continuation.resume(returning: true)
        } else {
            isPressed = true
        }
    }

    func next() async -> Bool {
        if isPressed {
            isPressed = false
            return true
        }
        callers += 1
        let number = callers
        return await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                // Cancelled before it began to wait: nothing waits.
                guard !Task.isCancelled else {
                    continuation.resume(returning: false)
                    return
                }
                waiting?.continuation.resume(returning: false)
                waiting = (number, continuation)
            }
        } onCancel: {
            Task { await self.stopWaiting(number) }
        }
    }

    /// Whether a caller waits now, for a test to begin at the right moment.
    var hasWaiting: Bool { waiting != nil }

    private func stopWaiting(_ number: Int) {
        guard let waiting, waiting.number == number else { return }
        self.waiting = nil
        waiting.continuation.resume(returning: false)
    }
}
