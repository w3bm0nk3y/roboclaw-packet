//! Unofficial Rust driver for Basicmicro RoboClaw motor controllers over packet serial.
//!
//! This crate is not affiliated with Basicmicro.
//!
//! The design and scope are defined in `SPEC.md` at the repository root.

// The crate is always `no_std`, so the core can never use the standard library by accident.
// The standard library is linked only when the "std" feature is on.
#![no_std]
// Library code must not panic (SPEC.md section 10). These lints are off in unit tests.
#![cfg_attr(
    not(test),
    deny(
        clippy::unwrap_used,
        clippy::expect_used,
        clippy::panic,
        clippy::indexing_slicing
    )
)]
// Every public item needs documentation (SPEC.md section 14, M6).
#![warn(missing_docs)]

#[cfg(feature = "std")]
extern crate std;
