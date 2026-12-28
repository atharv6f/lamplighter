// What each stop of the tour shows and says.

import Words

extension TourStop {
    /// The page of the made-up app that is shown.
    public var shows: Route {
        switch self {
        case .chat: .home
        case .jobs: .jobs
        case .memory: .memory
        case .skills: .skills
        }
    }

    /// What Lamplighter says there.
    public var says: AppWords {
        switch self {
        case .chat: "Start a chat here and ask me for anything."
        case .jobs: "Jobs are things I keep doing for you. This one watches flight prices."
        case .memory: "This is what I remember about you. You can edit it."
        case .skills: "Skills tell me how you like things done. You can add your own."
        }
    }

    /// Which stop it is, of how many: "2 of 4".
    public var count: AppWords {
        let place = (Self.allCases.firstIndex(of: self) ?? 0) + 1
        return "\(place) of \(Self.allCases.count)"
    }
}

/// The words on the tour's buttons.
public enum TourWords {
    /// Goes to the next stop.
    public static let next: AppWords = "Next"
    /// Ends the tour at its last stop.
    public static let done: AppWords = "Done"
}
