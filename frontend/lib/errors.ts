/** The backup copy refused a write: it serves reads only while the main server is offline. */
export class ReadOnlyError extends Error {}
