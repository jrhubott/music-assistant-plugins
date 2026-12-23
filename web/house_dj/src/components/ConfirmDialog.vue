<template>
  <AlertDialog :open="question !== null" @update:open="onOpenChange">
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{{ shown?.title }}</AlertDialogTitle>
        <AlertDialogDescription>{{ shown?.message }}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>{{ $t("cancel") }}</AlertDialogCancel>
        <AlertDialogAction @click="shown?.onConfirm()">
          {{ shown?.confirmLabel }}
        </AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>

<script setup lang="ts">
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { question, type Question } from "@/composables/useConfirm";
import { $t } from "@/plugins/i18n";
import { shallowRef, watch } from "vue";

// keeps the text while the dialog fades out
const shown = shallowRef<Question | null>(null);
watch(question, (asked) => {
  if (asked) shown.value = asked;
});

function onOpenChange(open: boolean) {
  if (!open) question.value = null;
}
</script>
