import { NextResponse } from "next/server";

export function proxy() {
  if (process.env.NODE_ENV === "development" && process.env.EVINEXUS_DEV_FIXTURES === "1") {
    return NextResponse.next();
  }
  return new NextResponse("Not found", { status: 404, headers: { "Cache-Control": "no-store" } });
}

export const config = { matcher: "/dev-workspace/:path*" };
