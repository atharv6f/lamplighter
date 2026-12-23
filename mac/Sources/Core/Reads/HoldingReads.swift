// A read held for as long as the task that asked for it runs: what a view's
// task does from the moment the view appears until it goes, or until the
// params it reads with change.

import LinkRecords

extension ReadLoader {
    /// Opens the read, holds it until the task that asked is cancelled, then
    /// closes it, with the params it was opened with.
    public func holdUntilCancelled<Params, Returns>(
        _ call: Call<Params, Returns>, _ params: Params
    ) async {
        await open(call, params)
        await untilCancelled()
        close(call, params)
    }

    /// Opens the read with each of the params in turn, holds them all until
    /// the task that asked is cancelled, then closes each.
    public func holdEachUntilCancelled<Params, Returns>(
        _ call: Call<Params, Returns>, _ each: [Params]
    ) async {
        for params in each {
            await open(call, params)
        }
        await untilCancelled()
        for params in each {
            close(call, params)
        }
    }

    /// Sends a read an open screen holds again and again, until the task that
    /// asked is cancelled. It is for what changes with nothing to tell of it,
    /// such as another app the owner opens.
    public func sendAgainUntilCancelled<Params, Returns>(
        _ call: Call<Params, Returns>, _ params: Params, every seconds: Double
    ) async {
        while await clock.wait(seconds: seconds) {
            await tryAgain(call, params)
        }
    }

    /// Opens the list, holds it until the task that asked is cancelled, then
    /// closes it, with the params it was opened with.
    public func holdListUntilCancelled<Params: PagedParams, Returns: PagedReturns>(
        _ call: Call<Params, Returns>, _ params: Params
    ) async {
        await openList(call, params)
        await untilCancelled()
        close(call, params)
    }
}

/// Returns once the task it runs in is cancelled: a task's sleep ends at
/// once when the task is cancelled. It reads no time.
private func untilCancelled() async {
    while !Task.isCancelled {
        try? await Task.sleep(nanoseconds: 3_600_000_000_000)
    }
}
