# hippocampus-wasm-tokenizer-example

<!-- TOC -->
* [hippocampus-wasm-tokenizer-example](#hippocampus-wasm-tokenizer-example)
  * [Features](#features)
  * [Usage](#usage)
<!-- TOC -->

hippocampus-wasm-tokenizer-example is a sample tokenizer plugin that demonstrates how to create custom tokenizers for hippocampus using WebAssembly.

## Features

- Split text on non-alphanumeric characters
- Lowercase tokens

## Usage

A tokenizer plugin is a WASM component implementing the WIT interface in `../hippocampus-core/wit/tokenizer.wit`:

```wit
world tokenizer {
  export tokenize: func(content: string) -> list<string>;
}
```

```sh
$ rustup target add wasm32-wasip1
$ cargo install wasm-tools
$ cargo build -p hippocampus-wasm-tokenizer-example --target wasm32-wasip1 --release
$ wasm-tools component new target/wasm32-wasip1/release/hippocampus_wasm_tokenizer_example.wasm -o /tmp/regex_tokenizer.wasm
$ wasm-tools validate /tmp/regex_tokenizer.wasm
```

```rust
use hippocampus_core::tokenizer::wasm::WasmTokenizer;

let tokenizer = WasmTokenizer::from_file("/path/to/regex_tokenizer.wasm")?;
let indexer = hippocampus_core::indexer::DocumentIndexer::new(
    document_storage,
    token_storage,
    tokenizer,
    schema,
);
```
