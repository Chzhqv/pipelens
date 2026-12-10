/** The bot's web server: one route for new tickets. */

import express from "express";

import { handleTicket } from "./bot";

const app = express();
app.use(express.json());

app.post("/tickets", async (req, res) => {
  const reply = await handleTicket(String(req.body.text ?? ""));
  res.json({ reply });
});

app.listen(3000);
