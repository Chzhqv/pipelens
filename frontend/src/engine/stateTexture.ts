/** Four numbers per item in a small texture: changing what is lit uploads a few kB and leaves the geometry alone. */
import { DataTexture, FloatType, NearestFilter, RGBAFormat } from 'three'

export class StateTexture {
  readonly texture: DataTexture
  readonly data: Float32Array

  constructor(items: number) {
    const width = Math.min(1024, Math.max(1, Math.ceil(Math.sqrt(items))))
    const height = Math.max(1, Math.ceil(items / width))
    this.data = new Float32Array(width * height * 4)
    this.texture = new DataTexture(this.data, width, height, RGBAFormat, FloatType)
    this.texture.minFilter = NearestFilter
    this.texture.magFilter = NearestFilter
    this.texture.needsUpdate = true
  }

  set(item: number, channel: number, value: number) {
    this.data[item * 4 + channel] = value
  }

  get(item: number, channel: number) {
    return this.data[item * 4 + channel]
  }

  upload() {
    this.texture.needsUpdate = true
  }

  dispose() {
    this.texture.dispose()
  }
}
