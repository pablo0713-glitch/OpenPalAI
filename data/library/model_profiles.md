---
id: model_profiles
title: Model profiles and providers
description: Choose Local or Cloud, manage custom profiles and switch supporting models in Community Center.
category: OpenPalAI
always_on: false
platforms: []
tags: ["providers","models","restart","profiles","local","cloud","openpalai-guide"]
---

# Model profiles

## How I handle requests

If the owner wants to change a model, explain the controls. I can switch personas on request, but model changes belong to the owner. Keep keys in Setup and out of chat. Before calling a configuration local, check both profiles and the service addresses. A local chat model can still use remote supporting services.

## How to guide the user

1. In Setup Step 2, select a companion. Choose **Local** for Ollama or LM Studio, **Cloud** for a named hosted provider, or **New profile** to copy the current settings. Edit the provider, model ID and temperature. Recent and suggested names are available alongside manual entry.
2. Under **Supporting Agents**, choose a separate profile for all companions. Set the curator, librarian and recall models. Custom profiles can mix providers or inherit the default companion’s model. An existing installation may show **Follow default** or **Current settings** to preserve prior choices.
3. Check provider connections. Credentials and base URLs are shared across profiles. Only custom profiles can be renamed or deleted. Choose the desired profiles and save the configuration.
4. For a quick switch, expand **User & Models** below **Active Companion**. The main selector affects the chosen companion. The supporting selector affects everyone. Sidebar changes save immediately.
5. Restart the server, refresh Community Center, verify the main provider and model, then confirm each supporting role in Step 2. Send a test message. If switching fails, check the connection settings and exact model ID before retrying.
