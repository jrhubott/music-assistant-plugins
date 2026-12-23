<script setup lang="ts">
import { nextTick, ref } from "vue";
import { commit, line, lights, zone } from "@/composables/useEditor";
import { showToast } from "@/composables/useToast";
import { readBackup, writeBackup } from "@/helpers/backup";
import { $n, $t } from "@/plugins/i18n";

// The server lets no plugin page download a file, so the user copies the text instead.
const mode = ref<"export" | "import">("export");
const text = ref("");
const problem = ref("");
const dialog = ref<HTMLDialogElement>();
const field = ref<HTMLTextAreaElement>();

async function show(name: "export" | "import"): Promise<void> {
  mode.value = name;
  problem.value = "";
  text.value = name === "export" ? writeBackup(zone.value, lights.value) : "";
  await nextTick();
  dialog.value?.showModal();
  field.value?.focus();
  field.value?.setSelectionRange(0, text.value.length);
  if (field.value) field.value.scrollTop = 0;
}

function copy(): void {
  field.value?.select();
  // the newer way to copy needs https, which a server at home often does not have
  if (!document.execCommand("copy")) {
    problem.value = $t("export.failed");
    return;
  }
  dialog.value?.close();
  showToast($t("export.copied"));
}

async function readFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (file) text.value = await file.text();
  // choosing the same file again has to count as a change
  input.value = "";
  problem.value = "";
}

function place(): void {
  const result = readBackup(text.value, lights.value);
  if (!result || !result.found) {
    problem.value = result ? $t("import.none") : $t("import.invalid");
    return;
  }
  line.value = null;
  commit(result.changes);
  dialog.value?.close();
  const done = $n("import.done", result.found);
  showToast(
    result.missing ? `${done} ${$n("import.missing", result.missing)}` : done,
  );
}
</script>

<template>
  <section>
    <div class="row backup">
      <h2>{{ $t("backup") }}</h2>
      <button type="button" @click="show('export')">
        {{ $t("export") }}
      </button>
      <button type="button" @click="show('import')">
        {{ $t("import") }}
      </button>
    </div>
    <dialog ref="dialog" class="wide" aria-labelledby="backup-title">
      <h2 id="backup-title">
        {{ mode === "export" ? $t("export.title") : $t("import.title") }}
      </h2>
      <p class="muted">
        {{ mode === "export" ? $t("export.text") : $t("import.text") }}
      </p>
      <textarea
        ref="field"
        v-model="text"
        rows="10"
        spellcheck="false"
        :readonly="mode === 'export'"
        :aria-label="$t('backup.field')"
        @input="problem = ''"
      ></textarea>
      <p v-if="problem" class="warning" role="alert">{{ problem }}</p>
      <div class="row">
        <button
          v-if="mode === 'export'"
          type="button"
          class="primary"
          @click="copy"
        >
          {{ $t("export.copy") }}
        </button>
        <template v-else>
          <button
            type="button"
            class="primary"
            :disabled="!text.trim()"
            @click="place"
          >
            {{ $t("import.confirm") }}
          </button>
          <label class="file">
            {{ $t("import.file") }}
            <input
              type="file"
              accept=".json,.txt,application/json,text/plain"
              @change="readFile"
            />
          </label>
        </template>
        <button type="button" @click="dialog?.close()">
          {{ $t("cancel") }}
        </button>
      </div>
    </dialog>
  </section>
</template>
