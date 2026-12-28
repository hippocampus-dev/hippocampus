const DATABASE_NAME = "auto-update";
const STORE_NAME = "handles";
const DIRECTORY_KEY = "directory";
const REPOSITORY_URL = "https://api.github.com/repos/hippocampus-dev/hippocampus";

function openDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE_NAME, 1);
    request.onupgradeneeded = () => {
      request.result.createObjectStore(STORE_NAME);
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function resolveParentDirectory(root, path, create) {
  const segments = path.split("/");
  let directory = root;
  for (const segment of segments.slice(0, -1)) {
    directory = await directory.getDirectoryHandle(segment, { create });
  }
  return { directory, name: segments.at(-1) };
}

export async function saveDirectoryHandle(handle) {
  const database = await openDatabase();
  await new Promise((resolve, reject) => {
    const transaction = database.transaction(STORE_NAME, "readwrite");
    transaction.objectStore(STORE_NAME).put(handle, DIRECTORY_KEY);
    transaction.oncomplete = () => resolve();
    transaction.onerror = () => reject(transaction.error);
  });
  database.close();
}

export async function loadDirectoryHandle() {
  const database = await openDatabase();
  const handle = await new Promise((resolve, reject) => {
    const request = database
      .transaction(STORE_NAME, "readonly")
      .objectStore(STORE_NAME)
      .get(DIRECTORY_KEY);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  database.close();
  return handle;
}

export function update() {
  return navigator.locks.request("auto-update", async () => {
    const items = await chrome.storage.local.get([
      "autoUpdateAuthorization",
      "autoUpdateFiles",
    ]);

    const root = await loadDirectoryHandle();
    if (root === undefined) {
      return;
    }
    if ((await root.queryPermission({ mode: "readwrite" })) !== "granted") {
      chrome.runtime.openOptionsPage();
      return;
    }

    const headers = items.autoUpdateAuthorization
      ? { Authorization: items.autoUpdateAuthorization }
      : {};
    const response = await fetch(
      `${REPOSITORY_URL}/git/trees/HEAD:extension?recursive=1`,
      { headers },
    );
    if (!response.ok) {
      throw new Error(`failed to fetch tree: ${response.status}`);
    }
    const tree = await response.json();

    const previousFiles = items.autoUpdateFiles ?? {};
    const files = {};
    const contents = new Map();
    for (const entry of tree.tree) {
      if (entry.type !== "blob") {
        continue;
      }
      files[entry.path] = entry.sha;
      let localFile = null;
      try {
        const { directory, name } = await resolveParentDirectory(
          root,
          entry.path,
          false,
        );
        localFile = await (await directory.getFileHandle(name)).getFile();
      } catch (error) {
        if (error.name !== "NotFoundError") {
          throw error;
        }
      }
      if (localFile !== null) {
        // https://git-scm.com/book/en/v2/Git-Internals-Git-Objects#_object_storage
        const digest = await crypto.subtle.digest(
          "SHA-1",
          await new Blob([`blob ${localFile.size}\0`, localFile]).arrayBuffer(),
        );
        const localSha = Array.from(new Uint8Array(digest), (byte) =>
          byte.toString(16).padStart(2, "0"),
        ).join("");
        if (localSha === entry.sha) {
          continue;
        }
      }
      const blob = await fetch(`${REPOSITORY_URL}/git/blobs/${entry.sha}`, {
        headers: { ...headers, Accept: "application/vnd.github.raw+json" },
      });
      if (!blob.ok) {
        throw new Error(`failed to fetch ${entry.path}: ${blob.status}`);
      }
      contents.set(entry.path, await blob.blob());
    }
    const removedPaths = Object.keys(previousFiles).filter(
      (path) => !(path in files),
    );

    for (const [path, content] of contents) {
      const { directory, name } = await resolveParentDirectory(
        root,
        path,
        true,
      );
      const file = await directory.getFileHandle(name, { create: true });
      const writable = await file.createWritable();
      await writable.write(content);
      await writable.close();
    }
    for (const path of removedPaths) {
      const { directory, name } = await resolveParentDirectory(
        root,
        path,
        false,
      );
      await directory.removeEntry(name);
    }

    await chrome.storage.local.set({ autoUpdateFiles: files });
    if (contents.size > 0 || removedPaths.length > 0) {
      chrome.runtime.reload();
    }
  });
}
