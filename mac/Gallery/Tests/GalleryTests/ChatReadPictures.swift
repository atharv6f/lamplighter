// A picture of a chat's page before its rows are in: the words while its
// first read is on its way, and the words with "Try again" when it failed.

import SwiftUI
import Testing

@testable import Screens

@Test @MainActor func aChatWhileItIsReadAndWhenItCouldNotBe() {
    let view = whitePage {
        ChatReading().frame(height: 120)
        ChatNotRead(retry: {}).frame(height: 120)
    }
    expectPicture(of: view, width: 640, named: "ChatReading", in: "blocks")
}
