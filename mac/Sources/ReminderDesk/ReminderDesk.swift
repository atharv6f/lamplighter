// What the small app for Reminders does with a request. The lists themselves
// are behind `ReminderLists`, so all of this is tested with made-up ones.

import Foundation

/// What the owner lets the app do with their reminders.
public enum ReminderAccess: Sendable {
    case allowed, refused, notAnswered
}

/// Why a reminder was not added.
public enum ReminderRefused: Error, Equatable {
    /// No list takes a reminder.
    case noList
    /// No list that takes one stays on this Mac.
    case noListHere
}

/// The owner's lists. A reminder is known in them by its mark alone, an address
/// that Reminders keeps with it and does not show.
public protocol ReminderLists {
    /// Asks for access if the owner was never asked, and waits until `until`.
    func access(until: Date) async -> ReminderAccess
    /// Whether a reminder with the mark is there.
    func hold(_ mark: URL) async -> Bool
    /// Adds the reminder with the mark. When this throws, nothing was added.
    func add(_ reminder: NewReminder, mark: URL) async throws
    /// Removes every reminder with the mark, and says whether there was one.
    func remove(_ mark: URL) async throws -> Bool
}

/// The mark of the reminder with this key.
func mark(of key: String) -> URL? {
    var address = URLComponents()
    (address.scheme, address.host, address.path) = ("lamplighter", "reminder", "/" + key)
    return address.url
}

/// Does what the request asks for in the lists, and gives the answer.
/// `now` and `isThere` are passed in so that a test controls both: the time,
/// and whether the service's folder is still there.
public func answer(
    _ request: ReminderRequest, lists: some ReminderLists,
    now: () -> Date = { Date() },
    isThere: (String) -> Bool = { FileManager.default.fileExists(atPath: $0) }
) async -> ReminderAnswer {
    guard let mark = mark(of: request.key) else { return .failed }
    switch await lists.access(until: request.until) {
    case .refused: return .notAllowed
    case .notAnswered: return .notAnswered
    case .allowed: break
    }
    let isHere = await lists.hold(mark)
    if request.act == .find { return isHere ? .here : .notHere }
    // Looked at last, right before the change: the service has told the owner
    // that nothing happened once it has given the request up.
    guard now() < request.until, isThere(request.folder) else { return .notAnswered }
    do {
        guard let reminder = request.reminder else {
            return try await lists.remove(mark) ? .removed : .notHere
        }
        if !isHere { try await lists.add(reminder, mark: mark) }
        return .added
    } catch ReminderRefused.noList {
        return .noList
    } catch ReminderRefused.noListHere {
        return .noListHere
    } catch {
        return .failed
    }
}
