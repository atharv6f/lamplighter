// An installed app that was opened outside the Applications folder, as from the
// window it was downloaded in. It can't be updated there, and macOS would keep
// running a service whose program goes away, so it does nothing but move.

import Observation
import Ports
import Words

/// The move to the Applications folder, which the owner presses once.
@MainActor @Observable public final class MovingIn {
    /// Whether the app is being moved.
    public private(set) var isMoving = false
    /// Whether the last try did not work.
    public private(set) var didNotMove = false
    @ObservationIgnored private let place: any AppPlace

    /// The move of the app in `place`, or nil for one that is where it should be.
    init?(place: any AppPlace) {
        guard !place.isInApplications() else { return nil }
        self.place = place
    }

    /// The owner's press. When it worked, this app ends.
    public func move() async {
        guard !isMoving else { return }
        isMoving = true
        didNotMove = false
        didNotMove = await !place.moveToApplications()
        isMoving = false
    }
}

/// What the app says before it is in the Applications folder.
public enum MovingInWords {
    /// The first line.
    public static let title: AppWords = "Move Lamplighter to your Applications folder"
    /// Why.
    public static let why: AppWords =
        "From there it can work in the background and stay up to date."
    /// The press.
    public static let move: AppWords = "Move it"
    /// After a try that did not work.
    public static let didNotMove: AppWords =
        "That didn't work. Drag Lamplighter to your Applications folder yourself, "
        + "then open it from there."
}
