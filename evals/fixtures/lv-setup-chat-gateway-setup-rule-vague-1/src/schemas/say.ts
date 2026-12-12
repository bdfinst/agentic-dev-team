import { z } from "zod";

export const SaySchema = z.object({
  room: z.string().min(1),
  text: z.string().min(1).max(2000),
});
