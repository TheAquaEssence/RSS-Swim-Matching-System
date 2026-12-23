import { z } from "zod";

// Avoid probing dynamic code generation under the desktop content security policy.
z.config({ jitless: true });

export { z };
