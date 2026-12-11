// The holder that joins a screen's builder to its view. SwiftUI reads the
// store through Observation while the builder runs inside `body`, so the view
// is drawn again when something the builder read changes, and only then. The
// builder keeps nothing and the view gets only the state it built.

import SwiftUI

/// A screen's state, built from its source's store each time what it read
/// changes, and handed to its view.
struct Held<State, Content: View>: View {
    let build: @MainActor () -> State
    let content: (State) -> Content

    /// Builds the state with `build` and draws it with `content`.
    init(
        _ build: @escaping @MainActor () -> State,
        @ViewBuilder content: @escaping (State) -> Content
    ) {
        self.build = build
        self.content = content
    }

    var body: some View {
        content(build())
    }
}
