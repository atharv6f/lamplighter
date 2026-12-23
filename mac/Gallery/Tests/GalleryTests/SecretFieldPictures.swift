// A picture of the secret's field. Only the empty field is drawn: no screen
// can put text into the box, and the dots for typed text are the Mac's own.

import Design
import SwiftUI
import Testing

@Test @MainActor func theSecretField() {
    let view = whitePage {
        SecretField("Secret value", box: SecretBox())
            .emptyWords("Secret value", isEmpty: true)
            .frame(width: 260)
    }
    expectPicture(of: view, named: "Secret field", in: "blocks")
}
