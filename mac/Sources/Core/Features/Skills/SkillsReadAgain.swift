// When a page of the area reads its reads again after one of its own acts.

/// Whether one of a page's acts has just come to an end that says the screen
/// reads again: forgotten with no answer, or refused with an entry that says
/// so. Each act is compared with itself, in the page's order, so a second
/// such end reads again too while the first still shows. A page with no act
/// runner holds no acts, so it never reads again from here.
public func skillsReadAgain(was: [ActState?], now: [ActState?]) -> Bool {
    zip(was, now).contains { was, now in
        was?.screenReadsAgain != true && now?.screenReadsAgain == true
    }
}
