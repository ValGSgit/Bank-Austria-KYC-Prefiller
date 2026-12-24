<script setup>
// One line of a page, enlarged, so single characters can be compared with the value.
import { computed, ref } from 'vue'
import { closeUpStyle } from '../close-up.js'

const props = defineProps({ page: { type: String, required: true }, box: { type: Array, required: true } })

const shape = ref(1.414) // of A4, until the picture has loaded
const style = computed(() => closeUpStyle(props.box, shape.value))
</script>

<template>
  <div v-if="style" class="close-up" :style="style.frame">
    <img :src="page" alt="Source line, enlarged" :style="style.image" @load="shape = $event.target.naturalHeight / $event.target.naturalWidth" />
  </div>
</template>

<style scoped>
.close-up { position: relative; overflow: hidden; border: 2px solid var(--flag-line); border-radius: var(--radius-sm); }
.close-up img { position: absolute; top: 0; height: auto; max-width: none; }
</style>
