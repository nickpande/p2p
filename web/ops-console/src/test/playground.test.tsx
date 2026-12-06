import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { PlaygroundPage } from "../components/playground/PlaygroundPage";
import { ApiContext } from "../api/context";

function createMockClient(overrides: Record<string, unknown> = {}) {
  return {
    listModels: vi.fn().mockResolvedValue({
      data: [
        {
          id: "llama-3.2-3b-instruct-q4",
          display_name: "Llama 3.2 3B Instruct",
          min_vram_mb: 0,
          min_ram_mb: 2048,
          max_context_tokens: 8192,
          quantization: "Q4_K_M",
          tier: "small",
          price_per_1m_usd: 0.06,
        },
      ],
    }),
    listProviders: vi.fn().mockResolvedValue({
      providers: [{ id: "prov_1", online: true, paused: false }],
    }),
    chatCompletionStream: vi.fn(),
    ...overrides,
  };
}

function renderPlayground(mockClient: ReturnType<typeof createMockClient>) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ApiContext.Provider
        value={
          {
            client: mockClient,
            creds: { baseUrl: "http://localhost:8000", adminSecret: "", apiKey: "user-key-1" },
            setCreds: vi.fn(),
          } as never
        }
      >
        <PlaygroundPage />
      </ApiContext.Provider>
    </QueryClientProvider>
  );
}

describe("PlaygroundPage", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("fills composer when clicking a suggestion chip", async () => {
    const client = createMockClient();
    renderPlayground(client);

    const chip = await screen.findByRole("button", { name: "Explain recursion simply" });
    fireEvent.click(chip);

    const textarea = screen.getByPlaceholderText("Message the network...") as HTMLTextAreaElement;
    expect(textarea.value).toBe("Explain recursion simply");
  });

  it("sends on Enter and inserts newline on Shift+Enter", async () => {
    const client = createMockClient({
      chatCompletionStream: vi.fn().mockResolvedValue({
        ok: true,
        body: new ReadableStream({
          start(controller) {
            controller.enqueue(new TextEncoder().encode('data: {"choices":[{"delta":{"content":"Hi!"}}]}\n\ndata: [DONE]\n\n'));
            controller.close();
          },
        }),
      }),
    });
    renderPlayground(client);

    await screen.findByText("Llama 3.2 3B Instruct");
    const textarea = screen.getByPlaceholderText("Message the network...") as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "Line 1" } });
    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: true });
    expect(client.chatCompletionStream).not.toHaveBeenCalled();

    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: false });
    await waitFor(() => expect(client.chatCompletionStream).toHaveBeenCalledTimes(1));
  });

  it("turns Send into Stop while streaming", async () => {
    let resolveRead: ((val: ReadableStreamReadResult<Uint8Array>) => void) | undefined;
    const client = createMockClient({
      chatCompletionStream: vi.fn().mockResolvedValue({
        ok: true,
        body: {
          getReader: () => ({
            read: () =>
              new Promise<ReadableStreamReadResult<Uint8Array>>((res) => {
                resolveRead = res;
              }),
          }),
        },
      }),
    });
    renderPlayground(client);

    await screen.findByText("Llama 3.2 3B Instruct");
    const textarea = screen.getByPlaceholderText("Message the network...");
    fireEvent.change(textarea, { target: { value: "Hello" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    const stopBtn = await screen.findByRole("button", { name: "Stop generating" });
    expect(stopBtn).toBeInTheDocument();

    fireEvent.click(stopBtn);
    resolveRead?.({ done: true, value: undefined });
  });

  it("keeps settings number inputs in sync with sliders", async () => {
    const client = createMockClient();
    renderPlayground(client);

    fireEvent.click(screen.getByRole("button", { name: "Generation settings" }));

    const maxTokensSlider = screen.getByLabelText("Max tokens slider") as HTMLInputElement;
    const maxTokensNum = screen.getByLabelText("Max tokens") as HTMLInputElement;
    fireEvent.change(maxTokensSlider, { target: { value: "512" } });
    expect(maxTokensNum.value).toBe("512");

    const tempNum = screen.getByLabelText("Temperature") as HTMLInputElement;
    const tempSlider = screen.getByLabelText("Temperature slider") as HTMLInputElement;
    fireEvent.change(tempNum, { target: { value: "1.2" } });
    expect(tempSlider.value).toBe("1.2");
  });

  it("shows inline error with Retry button on network error", async () => {
    const client = createMockClient({
      chatCompletionStream: vi.fn().mockRejectedValue(new Error("Network down")),
    });
    renderPlayground(client);

    await screen.findByText("Llama 3.2 3B Instruct");
    const textarea = screen.getByPlaceholderText("Message the network...");
    fireEvent.change(textarea, { target: { value: "Hello" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    const retryBtn = await screen.findByRole("button", { name: "Retry" });
    expect(retryBtn).toBeInTheDocument();

    fireEvent.click(retryBtn);
    await waitFor(() => expect(client.chatCompletionStream).toHaveBeenCalledTimes(2));
  });
});
