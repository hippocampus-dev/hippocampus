//! Hedged requests for reducing tail latency in distributed systems.
//!
//! Sends duplicate requests with staggered delays and returns the first response to complete, error or not, cancelling the rest, implementing the pattern described in ["The Tail at Scale"] (Dean & Barroso, 2013).
//!
//! ["The Tail at Scale"]: https://cacm.acm.org/magazines/2013/2/160173-the-tail-at-scale/fulltext
//!
//! # Examples
//!
//! ```rust,ignore
//! // Send up to 3 requests, each 100ms apart
//! let result = hedged::spawn(
//!     std::time::Duration::from_millis(100),
//!     2,  // 2 additional hedged requests
//!     || async { make_request().await }
//! ).await;
//! ```

use futures::FutureExt;

pub async fn spawn<O, F, T, E>(timeout: std::time::Duration, upto: usize, f: F) -> Result<T, E>
where
    F: Fn() -> O + Sync,
    O: std::future::Future<Output = Result<T, E>> + Send,
{
    let mut jobs: Vec<futures::future::BoxFuture<Result<T, E>>> = Vec::with_capacity(upto + 1);
    jobs.push(Box::pin(f()));
    for i in 1..=upto {
        if let Some(delay) = timeout.checked_mul(i as u32) {
            jobs.push(Box::pin(tokio::time::sleep(delay).then(|_| f())));
        }
    }

    let (r, _, _) = futures::future::select_all(jobs).await;
    r
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test(start_paused = true)]
    async fn fast_first_response_sends_no_hedge() {
        tokio::time::timeout(std::time::Duration::from_secs(3600), async {
            let call_count = std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0));

            let result: Result<usize, ()> = spawn(std::time::Duration::from_millis(100), 2, || {
                let call_count = call_count.clone();
                async move {
                    let index = call_count.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                    tokio::time::sleep(std::time::Duration::from_millis(50)).await;
                    Ok(index)
                }
            })
            .await;

            assert_eq!(result, Ok(0));
            tokio::time::sleep(std::time::Duration::from_secs(1)).await;
            assert_eq!(call_count.load(std::sync::atomic::Ordering::SeqCst), 1);
        })
        .await
        .unwrap();
    }

    #[tokio::test(start_paused = true)]
    async fn slow_responses_are_overtaken_by_last_hedge() {
        tokio::time::timeout(std::time::Duration::from_secs(3600), async {
            let call_count = std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0));
            let start = tokio::time::Instant::now();

            let result: Result<usize, ()> = spawn(std::time::Duration::from_millis(100), 2, || {
                let call_count = call_count.clone();
                async move {
                    let index = call_count.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                    let latency = if index < 2 { 1000 } else { 10 };
                    tokio::time::sleep(std::time::Duration::from_millis(latency)).await;
                    Ok(index)
                }
            })
            .await;

            assert_eq!(result, Ok(2));
            assert_eq!(start.elapsed(), std::time::Duration::from_millis(210));
            tokio::time::sleep(std::time::Duration::from_secs(1)).await;
            assert_eq!(call_count.load(std::sync::atomic::Ordering::SeqCst), 3);
        })
        .await
        .unwrap();
    }

    #[tokio::test(start_paused = true)]
    async fn fast_error_cancels_slow_success() {
        tokio::time::timeout(std::time::Duration::from_secs(3600), async {
            let call_count = std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0));
            let success_count = std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0));
            let start = tokio::time::Instant::now();

            let result: Result<usize, usize> =
                spawn(std::time::Duration::from_millis(100), 2, || {
                    let call_count = call_count.clone();
                    let success_count = success_count.clone();
                    async move {
                        let index = call_count.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                        if index == 0 {
                            tokio::time::sleep(std::time::Duration::from_millis(1000)).await;
                            success_count.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                            Ok(index)
                        } else {
                            tokio::time::sleep(std::time::Duration::from_millis(10)).await;
                            Err(index)
                        }
                    }
                })
                .await;

            assert_eq!(result, Err(1));
            assert_eq!(start.elapsed(), std::time::Duration::from_millis(110));
            tokio::time::sleep(std::time::Duration::from_secs(1)).await;
            assert_eq!(call_count.load(std::sync::atomic::Ordering::SeqCst), 2);
            assert_eq!(success_count.load(std::sync::atomic::Ordering::SeqCst), 0);
        })
        .await
        .unwrap();
    }

    #[tokio::test(start_paused = true)]
    async fn fast_error_sends_no_hedge() {
        tokio::time::timeout(std::time::Duration::from_secs(3600), async {
            let call_count = std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0));

            let result: Result<(), usize> = spawn(std::time::Duration::from_millis(100), 2, || {
                let call_count = call_count.clone();
                async move {
                    let index = call_count.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                    tokio::time::sleep(std::time::Duration::from_millis(10)).await;
                    Err(index)
                }
            })
            .await;

            assert_eq!(result, Err(0));
            tokio::time::sleep(std::time::Duration::from_secs(1)).await;
            assert_eq!(call_count.load(std::sync::atomic::Ordering::SeqCst), 1);
        })
        .await
        .unwrap();
    }
}
