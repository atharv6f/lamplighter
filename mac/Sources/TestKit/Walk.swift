// A walk: the routes the trial app opens one after another on the trial
// copy, and the made-up first messages of the chats it starts, read from a
// thread's file in `Walks/`. The trial app saves a picture of its window
// after each step, so a thread sees its screens drawn from a live service
// that holds only what the walk put in.

import Core
import Foundation

/// The steps of a walk, in order.
public struct Walk: Decodable, Sendable {
    /// The steps.
    public let steps: [WalkStep]

    /// Reads the walk in a file, by its path.
    public init(contentsOf file: URL) throws {
        guard let data = FileManager.default.contents(atPath: file.path) else {
            throw CocoaError(.fileReadNoSuchFile)
        }
        self = try JSONDecoder().decode(Walk.self, from: data)
    }
}

/// One step of a walk. A picture is taken once it is done.
public enum WalkStep: Decodable, Sendable, Equatable {
    /// Opens a route, as a fixture writes one.
    case open(Route)
    /// Starts a chat from the home page with this made-up first message,
    /// and opens it once the service saved it.
    case startChat(String)

    private enum CodingKeys: String, CodingKey {
        case open
        case startChat = "start_chat"
    }

    /// Reads `{"open": <route>}` or `{"start_chat": "<message>"}`.
    public init(from decoder: any Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        if let message = try fields.decodeIfPresent(String.self, forKey: .startChat) {
            self = .startChat(message)
        } else {
            self = .open(try fields.decode(FixtureRoute.self, forKey: .open).route)
        }
    }
}

/// The name of the picture taken after a step: its place in the walk, then
/// the route the window shows, such as "02-chat.png".
public func walkPictureName(number: Int, route: Route) -> String {
    let place = number < 10 ? "0\(number)" : "\(number)"
    return "\(place)-\(route.name.rawValue).png"
}

/// Where a walk's pictures go: `build/live/` in the package's folder, which
/// holds the `Walks/` folder of the walk's file.
public func walkPicturesFolder(walkFile: URL) -> URL {
    walkFile.deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("build/live", isDirectory: true)
}

extension TrialShell {
    /// Takes one step of a walk on the trial copy, and returns once the
    /// route is open, or the chat was started and opened.
    public func walk(_ step: WalkStep) async {
        switch step {
        case .open(let route):
            navigation.openTop(route)
        case .startChat(let message):
            navigation.openTop(.home)
            let start = HomeStart(acts: acts, navigation: navigation)
            start.draft = message
            await start.send(sendOut: false)
        }
    }
}
