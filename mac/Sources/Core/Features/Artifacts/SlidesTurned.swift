// What the script that shows slides tells the app: which slide is shown, or
// that the owner ended presenting.

import Foundation
import Words

/// What the script that shows slides says.
public enum SlidesTurned: Equatable, Sendable {
    /// A slide is shown, counted from 1, of so many.
    case shows(slide: Int, of: Int)
    /// Escape was pressed while presenting.
    case ends

    /// Reads the script's JSON. Nil for anything else: the page a script runs
    /// in is not the app's own.
    public init?(_ said: String) {
        guard let read = try? JSONDecoder().decode(Said.self, from: Data(said.utf8)) else {
            return nil
        }
        if read.ends == true {
            self = .ends
        } else if let slide = read.slide, let count = read.of, count > 0,
            (1...count).contains(slide)
        {
            self = .shows(slide: slide, of: count)
        } else {
            return nil
        }
    }

    private struct Said: Decodable {
        let slide: Int?
        let of: Int?
        let ends: Bool?
    }
}

/// The words round slides.
public enum SlidesWords {
    /// Shows the slides over the whole screen.
    public static let present: AppWords = "Present"

    /// Which slide is shown.
    public static func place(_ slide: Int, of count: Int) -> AppWords {
        "Slide \(slide) of \(count)"
    }
}
