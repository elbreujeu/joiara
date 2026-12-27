import { describe, expect, it } from "vitest";
import { matchPath, parseQuery } from "./router";

describe("matchPath", () => {
  it("matches static paths and trailing slashes", () => {
    expect(matchPath("/home", "/home")).toEqual({});
    expect(matchPath("/home/", "/home/")).toEqual({});
    expect(matchPath("/home", "/chat")).toBeNull();
  });

  it("extracts and decodes params", () => {
    expect(matchPath("/chat/conversations/:chatId", "/chat/conversations/42")).toEqual({
      chatId: "42",
    });
    expect(
      matchPath("/characters/:name", "/characters/hello%20world"),
    ).toEqual({ name: "hello world" });
  });

  it("supports wildcard routes", () => {
    expect(matchPath("/activity/*", "/activity/events/demo/index.html")).toEqual({
      "*": "events/demo/index.html",
    });
  });

  it("rejects partial and malformed matches", () => {
    expect(matchPath("/home", "/home/extra")).toBeNull();
    expect(matchPath("/a/:id", "/a")).toBeNull();
    expect(matchPath("/a/:id", "/a/%E0%A4%A")).toBeNull();
  });

  it("normalizes paths without a leading slash", () => {
    expect(matchPath("home", "home")).toEqual({});
  });
});

describe("parseQuery", () => {
  it("parses query strings with or without leading question mark", () => {
    const q = parseQuery("?a=1&b=two");
    expect(q.get("a")).toBe("1");
    expect(q.get("b")).toBe("two");
    expect(parseQuery("x=9").get("x")).toBe("9");
  });
});
