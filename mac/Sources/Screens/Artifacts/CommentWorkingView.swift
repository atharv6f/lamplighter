// What stands in an answer's place while a comment is worked on: in its card,
// and in the chat under what was written there.

import Core
import Design
import LinkRecords
import SwiftUI

/// One comment that is being worked on.
struct CommentWorking: View {
    let comment: CommentId
    let context: ScreenContext
    @Environment(\.ground) private var ground

    var body: some View {
        Phrase(CommentWords.working, TextRole.note.on(ground))
    }
}
