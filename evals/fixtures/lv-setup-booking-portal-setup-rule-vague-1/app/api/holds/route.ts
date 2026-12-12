import { z } from "zod";

const Body = z.object({ roomId: z.string(), nights: z.number().int().positive() });

export async function POST(request: Request) {
  const body = Body.parse(await request.json());
  return Response.json({ roomId: body.roomId, holdMinutes: 15 });
}
